"""Version metadata, opt-in verified updates (non-Docker), and safe storage maintenance."""
from contextlib import closing
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import threading
import time
from urllib.parse import urljoin, urlsplit

ROOT = Path(__file__).resolve().parent
DEFAULT_META = {"version": "0.1.0-alpha.8", "channel": "alpha", "build": "2027.01.02"}
DEFAULT_UPDATE_FEED = "https://api.github.com/repos/FarEastSea/AgentRelay/releases?per_page=10"
_MAX_DOWNLOAD_BYTES = 300 * 1024 * 1024
_MAX_REDIRECTS = 5
_UPDATE_CACHE = {"at": 0.0, "result": None, "feed": ""}
_DOWNLOAD_STATE = {"status": "idle", "downloaded": 0, "total": 0, "percent": 0, "path": "", "sha256": "", "channel": "", "error": ""}
_LOCK = threading.Lock()

UPDATE_CHANNELS = (
    {"id": "auto", "label": "自动测速（推荐）", "prefix": ""},
    {"id": "github", "label": "GitHub 直连", "prefix": ""},
    {"id": "ghfast", "label": "ghfast.top 加速", "prefix": "https://ghfast.top/"},
    {"id": "ghproxy_net", "label": "ghproxy.net 加速", "prefix": "https://ghproxy.net/"},
    {"id": "hk_ghproxy", "label": "hk.gh-proxy.com 加速", "prefix": "https://hk.gh-proxy.com/"},
)


def list_update_channels():
    return [{"id": c["id"], "label": c["label"]} for c in UPDATE_CHANNELS]


def _apply_channel(url, channel_id):
    if channel_id in ("auto", "github"):
        return url
    parsed = urlsplit(str(url or ""))
    if parsed.hostname != "github.com":
        return url
    for ch in UPDATE_CHANNELS:
        if ch["id"] == channel_id and ch["prefix"]:
            return ch["prefix"] + url
    return url


def _candidate_channels(url, channel="auto"):
    valid_ids = {c["id"]: c for c in UPDATE_CHANNELS}
    if channel and channel != "auto" and channel in valid_ids:
        picked = valid_ids[channel]
        items = [(picked["id"], picked["label"], _apply_channel(url, picked["id"]))]
        if channel != "github":
            items.append(("github", "GitHub 直连", url))
        return items
    # Auto mode: probe all mirrors + direct GitHub concurrently and rank by latency.
    import concurrent.futures
    import httpx
    candidates = [c for c in UPDATE_CHANNELS if c["id"] != "auto"]
    parsed = urlsplit(str(url or ""))
    if parsed.hostname != "github.com":
        return [("github", "直连", url)]

    def probe(ch):
        target = _apply_channel(url, ch["id"])
        t0 = time.monotonic()
        try:
            with httpx.Client(trust_env=_trust_env(target), timeout=3.0, follow_redirects=False) as client:
                resp = client.get(target, headers={"Range": "bytes=0-0"})
                if resp.status_code in (200, 206, 301, 302, 303, 307, 308):
                    return (time.monotonic() - t0, ch["id"], ch["label"], target)
        except Exception:
            pass
        return None

    ranked = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(candidates)) as pool:
        for res in pool.map(probe, candidates):
            if res is not None:
                ranked.append(res)
    ranked.sort(key=lambda item: item[0])
    ordered = [(cid, label, target) for _, cid, label, target in ranked]
    seen = {cid for cid, _, _ in ordered}
    for ch in candidates:
        if ch["id"] not in seen:
            ordered.append((ch["id"], ch["label"], _apply_channel(url, ch["id"])))
    return ordered


def load_version():
    candidates = [ROOT / "version.json", ROOT.parent / "version.json"]
    path = next((p for p in candidates if p.is_file()), None)
    if path is None:
        return dict(DEFAULT_META)
    try:
        data = json.loads(path.read_text("utf-8"))
        if isinstance(data, dict) and isinstance(data.get("version"), str):
            return {
                "version": data["version"][:40],
                "channel": str(data.get("channel", "preview"))[:24],
                "build": str(data.get("build", ""))[:24],
            }
    except (OSError, ValueError):
        pass
    return dict(DEFAULT_META)


def _version_key(text):
    clean = str(text or "").strip().lstrip("vV")
    match = re.match(r"^(\d+)\.(\d+)\.(\d+)(?:-([0-9A-Za-z.-]+))?", clean)
    if not match:
        return (0, 0, 0, 0, ())
    major, minor, patch = int(match.group(1)), int(match.group(2)), int(match.group(3))
    pre = match.group(4) or ""
    pre_parts = tuple((0, int(p)) if p.isdigit() else (1, p.lower()) for p in re.split(r"[.-]", pre) if p)
    # Stable release ranks above pre-release with same major.minor.patch.
    return (major, minor, patch, 0 if pre else 1, pre_parts)


def is_newer(candidate, current):
    return _version_key(candidate) > _version_key(current)


def deployment_mode(local):
    forced = os.environ.get("AGENTRELAY_DEPLOYMENT", "").strip().lower()
    if forced in ("docker", "container", "nas"):
        return "docker"
    if not local:
        return "docker"
    if os.name == "nt":
        return "desktop"
    return "web"


def _trust_env(url):
    host = urlsplit(str(url or "")).hostname
    return host not in (None, "127.0.0.1", "localhost", "::1")


def _allowed_url(url):
    try:
        parsed = urlsplit(str(url or ""))
    except ValueError:
        return False
    if parsed.scheme == "https" and parsed.hostname:
        return True
    if parsed.scheme == "http" and parsed.hostname in ("127.0.0.1", "localhost"):
        return True
    return False


def update_status(local):
    meta = load_version()
    mode = deployment_mode(local)
    feed = os.environ.get("AGENTRELAY_UPDATE_URL", "").strip() or DEFAULT_UPDATE_FEED
    supported = mode != "docker"
    with _LOCK:
        cached = _UPDATE_CACHE["result"] if _UPDATE_CACHE["feed"] == feed else None
    reason = ""
    if not supported:
        reason = "当前为 Docker / 服务端部署，请通过镜像或部署工具更新。"
    elif not _allowed_url(feed):
        reason = "更新源地址无效。"
    return {
        **meta,
        "mode": mode,
        "update_supported": supported,
        "feed_configured": bool(feed and _allowed_url(feed)),
        "reason": reason,
        "checked_at": cached.get("checked_at") if cached else None,
        "latest": cached.get("latest") if cached else None,
        "available": bool(cached and cached.get("available")) if supported else False,
        "notes": cached.get("notes", "") if cached else "",
        "download_url": cached.get("download_url", "") if cached else "",
        "sha256": cached.get("sha256", "") if cached else "",
        "size": cached.get("size", 0) if cached else 0,
    }


def _select_release(payload, current_version):
    if isinstance(payload, dict):
        return payload
    if not isinstance(payload, list):
        raise ValueError("更新清单格式无效")
    allow_prerelease = "-" in str(current_version or "")
    candidates = [
        item for item in payload
        if isinstance(item, dict)
        and isinstance(item.get("tag_name"), str)
        and not item.get("draft")
        and (allow_prerelease or not item.get("prerelease"))
    ]
    if not candidates:
        raise ValueError("暂未找到匹配的发布版本")
    return max(candidates, key=lambda item: _version_key(item.get("tag_name")))


def _pick_installer_asset(assets):
    best = None
    best_rank = 99
    for asset in assets or []:
        if not isinstance(asset, dict):
            continue
        name = str(asset.get("name") or "")
        low = name.lower()
        if not low.endswith(".exe") or low.endswith(".sig"):
            continue
        if "x64-setup.exe" in low:
            rank = 0
        elif "setup.exe" in low and name != "AgentRelaySetup.exe":
            rank = 1
        elif name == "AgentRelaySetup.exe":
            rank = 2
        else:
            continue
        if rank < best_rank:
            best = asset
            best_rank = rank
    return best


def _parse_manifest(manifest):
    # Support both GitHub Releases API JSON and custom AgentRelay manifest JSON.
    if "tag_name" in manifest and isinstance(manifest.get("tag_name"), str):
        latest = manifest["tag_name"].strip()[:40]
        notes = str(manifest.get("body") or "")[:2000]
        dl_url = ""
        sha = ""
        size = 0
        asset = _pick_installer_asset(manifest.get("assets"))
        if asset:
            dl_url = str(asset.get("browser_download_url", ""))
            digest = str(asset.get("digest") or "")
            sha = digest.removeprefix("sha256:").lower().strip()
            size = asset.get("size", 0)
        return latest, notes, dl_url, sha, size
    if not isinstance(manifest.get("version"), str):
        raise ValueError("更新清单格式无效")
    latest = manifest["version"].strip()[:40]
    notes = str(manifest.get("notes", ""))[:2000]
    assets = manifest.get("assets") if isinstance(manifest.get("assets"), dict) else {}
    win_asset = assets.get("windows-x64") if isinstance(assets.get("windows-x64"), dict) else {}
    return (
        latest,
        notes,
        str(win_asset.get("url", "")),
        str(win_asset.get("sha256", "")).lower().strip(),
        win_asset.get("size", 0),
    )


def check_update(local, feed_url=None):
    status = update_status(local)
    if not status["update_supported"]:
        return status
    url = (feed_url or os.environ.get("AGENTRELAY_UPDATE_URL", "") or DEFAULT_UPDATE_FEED).strip()
    if not url:
        return status
    if not _allowed_url(url):
        raise ValueError("更新源必须为 HTTPS（或本机回环调试地址）")
    import httpx
    headers = {"Accept": "application/vnd.github+json", "User-Agent": "AgentRelay-Office"}
    with httpx.Client(trust_env=_trust_env(url), timeout=10, follow_redirects=False, headers=headers) as client:
        response = client.get(url)
        response.raise_for_status()
        raw = response.content
    if len(raw) > 512 * 1024:
        raise ValueError("更新清单超出安全大小限制")
    payload = json.loads(raw.decode("utf-8"))
    manifest = _select_release(payload, status["version"])
    latest, notes, dl_url, sha, size = _parse_manifest(manifest)
    if dl_url and (not _allowed_url(dl_url) or not re.fullmatch(r"[0-9a-f]{64}", sha)):
        dl_url = ""
        sha = ""
        size = 0
    if not isinstance(size, int) or size < 0 or size > _MAX_DOWNLOAD_BYTES:
        size = 0
    available = is_newer(latest, status["version"])
    result = {
        "checked_at": time.time(),
        "latest": latest,
        "available": available,
        "notes": notes,
        "download_url": dl_url if available else "",
        "sha256": sha if available else "",
        "size": size if available else 0,
    }
    with _LOCK:
        _UPDATE_CACHE.update(at=time.time(), result=result, feed=url)
    return {**status, **result, "reason": "发现新版本" if available else "当前已是最新版本"}


def download_progress():
    with _LOCK:
        return dict(_DOWNLOAD_STATE)


def start_verified_update_download(url, expected_sha256, dest_dir, expected_size=0, channel="auto"):
    if not _allowed_url(url) or not re.fullmatch(r"[0-9a-f]{64}", str(expected_sha256 or "").lower()):
        raise ValueError("下载地址或 SHA-256 校验摘要无效")
    with _LOCK:
        if _DOWNLOAD_STATE["status"] == "downloading":
            return dict(_DOWNLOAD_STATE)
        _DOWNLOAD_STATE.update(
            status="downloading",
            downloaded=0,
            total=max(0, int(expected_size or 0)),
            percent=0,
            path="",
            sha256=expected_sha256.lower(),
            channel="正在测速…" if channel == "auto" else channel,
            error="",
        )

    def _on_progress(downloaded, total):
        with _LOCK:
            use_total = total if total > 0 else _DOWNLOAD_STATE["total"]
            pct = min(99, int(downloaded * 100 / use_total)) if use_total > 0 else 0
            _DOWNLOAD_STATE.update(downloaded=downloaded, total=use_total, percent=pct)

    def _run():
        last_err = ""
        try:
            for _cid, label, target_url in _candidate_channels(url, channel):
                with _LOCK:
                    _DOWNLOAD_STATE.update(channel=label, downloaded=0, percent=0, error="")
                try:
                    res = download_verified_update(target_url, expected_sha256, dest_dir, on_progress=_on_progress)
                    with _LOCK:
                        _DOWNLOAD_STATE.update(
                            status="done",
                            downloaded=res["size"],
                            total=res["size"],
                            percent=100,
                            path=res["path"],
                            sha256=res["sha256"],
                            channel=label,
                            error="",
                        )
                    return
                except Exception as exc:
                    last_err = f"{label}: {exc}"
            with _LOCK:
                _DOWNLOAD_STATE.update(status="error", error=last_err or "所有下载渠道均失败")
        except Exception as exc:
            with _LOCK:
                _DOWNLOAD_STATE.update(status="error", error=str(exc))

    threading.Thread(target=_run, daemon=True).start()
    return download_progress()


def download_verified_update(url, expected_sha256, dest_dir, *, on_progress=None):
    if not _allowed_url(url) or not re.fullmatch(r"[0-9a-f]{64}", str(expected_sha256 or "").lower()):
        raise ValueError("下载地址或 SHA-256 校验摘要无效")
    expected = expected_sha256.lower()
    folder = Path(dest_dir)
    folder.mkdir(parents=True, exist_ok=True)
    # Remove any previously downloaded update installers so files never accumulate.
    for old in folder.glob("AgentRelaySetup-update-*.exe"):
        try:
            old.unlink()
        except OSError:
            pass
    import httpx
    hasher = hashlib.sha256()
    total = 0
    fd, tmp_name = tempfile.mkstemp(dir=folder, prefix=".update-", suffix=".part")
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as out:
            with httpx.Client(trust_env=_trust_env(url), timeout=60, follow_redirects=False) as client:
                current_url = url
                for hop in range(_MAX_REDIRECTS + 1):
                    with client.stream("GET", current_url) as resp:
                        if resp.status_code in (301, 302, 303, 307, 308):
                            if hop == _MAX_REDIRECTS:
                                raise ValueError("更新下载地址重定向次数过多")
                            location = resp.headers.get("location", "")
                            next_url = urljoin(current_url, location)
                            if not location or not _allowed_url(next_url):
                                raise ValueError("更新包重定向到不安全的地址")
                            current_url = next_url
                            continue
                        resp.raise_for_status()
                        content_len = resp.headers.get("content-length", "")
                        expected_len = int(content_len) if content_len.isdecimal() else 0
                        for chunk in resp.iter_bytes(65536):
                            total += len(chunk)
                            if total > _MAX_DOWNLOAD_BYTES:
                                raise ValueError("更新包超过 300 MiB 限制")
                            hasher.update(chunk)
                            out.write(chunk)
                            if on_progress:
                                on_progress(total, expected_len)
                        break
        actual = hasher.hexdigest()
        if actual != expected:
            raise ValueError("更新包 SHA-256 校验不通过，已丢弃")
        final_path = folder / f"AgentRelaySetup-update-{expected[:12]}.exe"
        if final_path.exists():
            final_path.unlink()
        tmp_path.rename(final_path)
        return {"path": str(final_path), "sha256": actual, "size": total}
    finally:
        tmp_path.unlink(missing_ok=True)


def _file_size(path):
    try:
        return path.stat().st_size if path.is_file() and not path.is_symlink() else 0
    except OSError:
        return 0


def _dir_size(path):
    total = 0
    if not path.is_dir() or path.is_symlink():
        return 0
    for item in path.rglob("*"):
        if item.is_file() and not item.is_symlink():
            try:
                total += item.stat().st_size
            except OSError:
                pass
    return total


def cleanup_update_installers(updates_dir):
    """Remove downloaded update installers after upgrade completes so files never accumulate."""
    with _LOCK:
        if _DOWNLOAD_STATE["status"] == "downloading":
            return 0, 0
    folder = Path(updates_dir)
    if not folder.is_dir() or folder.is_symlink():
        return 0, 0
    removed = 0
    freed = 0
    for pattern in ("AgentRelaySetup-update-*.exe", ".update-*.part"):
        for item in folder.glob(pattern):
            try:
                if item.is_symlink() or not item.is_file():
                    continue
                size = item.stat().st_size
                item.unlink()
                removed += 1
                freed += size
            except OSError:
                continue
    return removed, freed


def stale_temp_files(min_age_seconds=7200):
    now = time.time()
    temp_root = Path(tempfile.gettempdir())
    found = []
    if not temp_root.is_dir():
        return found
    for pattern in ("AgentRelay-*.exe", "relay-run-*", "agentrelay-*"):
        for item in temp_root.glob(pattern):
            try:
                if item.is_symlink():
                    continue
                if now - item.stat().st_mtime >= min_age_seconds:
                    found.append(item)
            except OSError:
                continue
    return found


def cleanup_stale_temp(min_age_seconds=7200):
    import shutil
    removed = 0
    freed = 0
    for item in stale_temp_files(min_age_seconds):
        try:
            size = _dir_size(item) if item.is_dir() else _file_size(item)
            if item.is_dir():
                shutil.rmtree(item, ignore_errors=True)
            else:
                item.unlink(missing_ok=True)
            if not item.exists():
                removed += 1
                freed += size
        except OSError:
            continue
    return {"removed": removed, "freed_bytes": freed}


def storage_report(data_dir, board=None):
    root = Path(data_dir)
    db_path = root / "office.sqlite3"
    wal_path = root / "office.sqlite3-wal"
    shm_path = root / "office.sqlite3-shm"
    caches = list(root.glob("*.blocks.sqlite"))
    worlds_dir = root / "worlds"
    if worlds_dir.is_dir():
        caches.extend(worlds_dir.glob("*/*.blocks.sqlite"))
    expired_uploads = 0
    cancelled_blocks = 0
    if board is not None:
        try:
            with board.tx() as db:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "uploads" in tables:
                    expired_uploads = db.execute("SELECT COUNT(*) FROM uploads WHERE expires<=?", (time.time(),)).fetchone()[0]
                if "source_blocks" in tables and "work" in tables:
                    cancelled_blocks = db.execute(
                        "SELECT COUNT(*) FROM source_blocks WHERE work IN (SELECT id FROM work WHERE state='cancelled')"
                    ).fetchone()[0]
        except sqlite3.Error:
            pass
    temp_items = stale_temp_files(7200)
    temp_bytes = sum(_dir_size(p) if p.is_dir() else _file_size(p) for p in temp_items)
    update_files = list((root / "updates").glob("AgentRelaySetup-update-*.exe")) if (root / "updates").is_dir() else []
    update_bytes = sum(_file_size(p) for p in update_files)
    return {
        "data_dir": str(root),
        "db_bytes": _file_size(db_path),
        "wal_bytes": _file_size(wal_path) + _file_size(shm_path),
        "cache_bytes": sum(_file_size(p) for p in caches),
        "cache_files": len(caches),
        "worlds_bytes": _dir_size(worlds_dir),
        "update_bytes": update_bytes,
        "temp_bytes": temp_bytes,
        "temp_items": len(temp_items),
        "expired_uploads": expired_uploads,
        "cancelled_blocks": cancelled_blocks,
        "total_bytes": _dir_size(root),
    }


def cleanup_storage(data_dir, board=None, *, clear_caches=True, clear_temp=True,
                    clear_updates=True, prune_cancelled_blocks=True, vacuum=False):
    root = Path(data_dir)
    freed = 0
    actions = []
    if board is not None:
        try:
            with board.tx() as db:
                tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
                if "uploads" in tables:
                    cur = db.execute("DELETE FROM uploads WHERE expires<=?", (time.time(),))
                    if cur.rowcount:
                        actions.append(f"清理过期上传分片 {cur.rowcount} 条")
                if prune_cancelled_blocks and "source_blocks" in tables and "work" in tables:
                    db.execute("DELETE FROM visible_blocks WHERE work IN (SELECT id FROM work WHERE state='cancelled')")
                    cur = db.execute("DELETE FROM source_blocks WHERE work IN (SELECT id FROM work WHERE state='cancelled')")
                    if cur.rowcount:
                        actions.append(f"清理已取消任务源码块 {cur.rowcount} 条")
        except sqlite3.Error:
            pass
        try:
            with closing(sqlite3.connect(board.path, timeout=10)) as conn:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
                if vacuum:
                    conn.execute("VACUUM")
                    actions.append("压缩数据库")
        except sqlite3.Error:
            pass
    if clear_caches:
        from source_cache import clear
        for name in ("device.json", "desktop-node.json"):
            target = root / name
            cache_file = target.with_name(target.name + ".blocks.sqlite")
            before = _file_size(cache_file)
            if before:
                try:
                    clear(target)
                except (OSError, sqlite3.Error):
                    pass
                try:
                    cache_file.unlink(missing_ok=True)
                except OSError:
                    pass
                freed += max(0, before - _file_size(cache_file))
        if (root / "worlds").is_dir():
            for world_cache in (root / "worlds").glob("*/*.blocks.sqlite"):
                before = _file_size(world_cache)
                if before:
                    try:
                        world_cache.unlink()
                        freed += before
                    except OSError:
                        pass
        if freed:
            actions.append("清理传输块缓存")
    if clear_updates and (root / "updates").is_dir():
        for item in (root / "updates").glob("*"):
            size = _file_size(item)
            try:
                item.unlink()
                freed += size
            except OSError:
                pass
        if actions or True:
            try:
                (root / "updates").rmdir()
            except OSError:
                pass
    if clear_temp:
        temp_res = cleanup_stale_temp(7200)
        freed += temp_res["freed_bytes"]
        if temp_res["removed"]:
            actions.append(f"清理陈旧临时文件 {temp_res['removed']} 项")
    return {"freed_bytes": freed, "actions": actions, "report": storage_report(root, board)}
