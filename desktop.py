"""Read-only Antigravity desktop metadata and exported usage."""
import json
import os
import subprocess
import time
import sqlite3
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import url2pathname
from uuid import UUID


def root():
    return Path.home()/".gemini/antigravity"


def local_path(value):
    if not isinstance(value, str) or not value:
        return None
    if value.lower().startswith("file:"):
        uri = urlsplit(value)
        if uri.netloc not in ("", "localhost") or uri.query or uri.fragment:
            return None
        value = url2pathname(uri.path.replace("%3A", ":").replace("%3a", ":"))
    if value.startswith("\\\\?\\") and len(value) >= 7 and value[4].isalpha() and value[5:7] == ":\\":
        value = value[4:]
    if value.startswith("/") and value[2:5].lower()=="%3a":
        value = url2pathname(value.replace("%3A", ":").replace("%3a", ":"))
    if len(value) >= 4 and value[0] == "/" and value[1].isalpha() and value[2:4] == ":/":
        value = value[1:]
    if value.startswith(("//", "\\\\")):
        return None
    path = Path(value)
    return path.resolve() if path.is_absolute() else None


def workspace(sid, base=None):
    db = (base or root())/"conversation_summaries.db"
    with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True, timeout=1)) as conn:
        row = conn.execute("SELECT workspace_uris FROM conversation_summaries WHERE conversation_id=?", (sid,)).fetchone()
    if not row or not row[0]:
        return None
    values = json.loads(row[0])
    if isinstance(values, list) and len(values) == 1:
        return local_path(values[0])
    return None


def require_closed():
    if os.name == "nt":
        result = subprocess.run(["tasklist.exe","/FO","CSV","/NH","/FI","IMAGENAME eq Antigravity.exe"],
                                check=True, capture_output=True, timeout=10)
        if not result.stdout.strip() or b"antigravity.exe" in result.stdout.lower():
            raise ValueError("Exit Antigravity before accessing its desktop session")


def check_export(conn, sid, file):
    if not file.is_file():
        return
    indexed = conn.execute("SELECT step_count,last_user_input_step_index FROM conversation_summaries "
                           "WHERE conversation_id=?", (sid,)).fetchone()
    last = user = -1
    with file.open("rb") as stream:
        for line in stream:
            if not line.endswith(b"\n"):
                raise ValueError("Antigravity transcript still being written")
            item = json.loads(line)
            last = item["step_index"]
            if item.get("type") == "USER_INPUT":
                user = last
    if indexed != (last+1, user):
        raise ValueError(f"Antigravity history mismatch (steps, last user): index {indexed}, "
                         f"transcript {(last+1, user)}. Paused.")


def require_idle(sid, project, base=None, *, settling=False):
    if base is None:
        require_closed()
    db = (base or root())/"conversation_summaries.db"
    deadline = time.monotonic() + 6
    while True:
        try:
            with closing(sqlite3.connect(db.as_uri()+"?mode=ro", uri=True, timeout=1)) as conn:
                row = conn.execute(
                    "SELECT status, not_fully_idle, killed, workspace_uris "
                    "FROM conversation_summaries WHERE conversation_id=?", (sid,)
                ).fetchone()
                if row and row[:3] == ("CASCADE_RUN_STATUS_IDLE",0,0):
                    file = (base or root())/"brain"/str(sid)/".system_generated/logs/transcript_full.jsonl"
                    check_export(conn, sid, file)
        except sqlite3.Error as exc:
            raise ValueError("Desktop state unavailable. Paused.") from exc
        if not (settling and row and row[:3] == ("",0,0) and time.monotonic() < deadline):
            break
        time.sleep(0.15)
    if settling and base is None:
        require_closed()
    if not row or row[:3] != ("CASCADE_RUN_STATUS_IDLE", 0, 0):
        raise ValueError("Desktop session busy, stopped or unknown. Paused.")
    paths = json.loads(row[3] or "[]")
    if not isinstance(paths, list) or len(paths) != 1 or local_path(paths[0]) != Path(project).resolve():
        raise ValueError("Desktop workspace missing, ambiguous or mismatched. Paused.")


def history_revision(sid, base=None):
    log = (base or root())/"brain"/str(UUID(sid))/".system_generated/logs/transcript_full.jsonl"
    try:
        info = log.stat()
    except FileNotFoundError:
        return None
    return [info.st_size, info.st_mtime_ns]


def check_revision(cfg):
    revision = history_revision(cfg["agy_id"])
    if cfg.setdefault("agy_revision",revision) != revision:
        raise ValueError("Antigravity transcript changed outside this run. Check for manual takeover.")


def usage(file):
    steps = {}
    with file.open("rb") as stream:
        for line in stream:
            if not line.endswith(b"\n"):
                break
            item = json.loads(line)
            if not isinstance(item.get("step_index"), int):
                continue
            keys = ("input_tokens","output_tokens","cache_read_tokens","cache_write_tokens")
            if any(k in item for k in keys):
                counts = tuple(item.get(k,0) for k in keys)
                if all(type(n) is int and n >= 0 for n in counts):
                    steps[item["step_index"]] = counts
    return (len(steps), *(sum(col) for col in zip(*steps.values()))) if steps else (0,0,0,0,0)


def inspect(sid=None, project=None):
    logs = list((root()/"brain").glob("*/.system_generated/logs/transcript_full.jsonl"))
    print("Desktop transcripts:", len(logs))
    if not sid:
        for file in logs:
            try:
                print(str(UUID(file.parents[2].name)))
            except ValueError:
                continue
        return
    file = root()/"brain"/str(UUID(sid))/".system_generated/logs/transcript_full.jsonl"
    print("Counted steps, input, output, cache read, cache write:", usage(file))
    try:
        print("Indexed workspace:", workspace(sid) or "unknown or multiple")
        require_idle(str(UUID(sid)), project or Path.cwd(), base=root())
        print("Desktop index: idle, project matched")
    except ValueError as exc:
        print(exc)
    except sqlite3.Error:
        print("Workspace index unavailable. Transcript only.")
