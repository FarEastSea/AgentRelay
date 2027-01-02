import json
import os
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import app_maintenance
import office_install
from office_store import Board


class TestMaintenance(unittest.TestCase):
    def test_version_compare(self):
        self.assertTrue(app_maintenance.is_newer("0.2.0", "0.2.0-preview"))
        self.assertTrue(app_maintenance.is_newer("0.3.0-preview", "0.2.9"))
        self.assertTrue(app_maintenance.is_newer("0.1.0-alpha.10", "0.1.0-alpha.2"))
        self.assertFalse(app_maintenance.is_newer("0.2.0-preview", "0.2.0-preview"))
        self.assertFalse(app_maintenance.is_newer("0.1.9", "0.2.0-preview"))

    def test_select_release_list(self):
        releases = [
            {"tag_name": "v0.1.0-alpha.3", "draft": True, "prerelease": True},
            {"tag_name": "v0.1.0-alpha.2", "draft": False, "prerelease": True},
            {"tag_name": "v0.1.0-alpha.1", "draft": False, "prerelease": True},
            {"tag_name": "v0.0.9", "draft": False, "prerelease": False},
        ]
        self.assertEqual(app_maintenance._select_release(releases, "0.1.0-alpha.1")["tag_name"], "v0.1.0-alpha.2")
        self.assertEqual(app_maintenance._select_release(releases, "0.0.8")["tag_name"], "v0.0.9")

    def test_github_release_manifest_parse_prefers_tauri_nsis(self):
        sha = "a" * 64
        sha_old = "b" * 64
        sample = {
            "tag_name": "v0.1.0-alpha.2",
            "body": "Release notes",
            "assets": [
                {
                    "name": "AgentRelaySetup.exe",
                    "browser_download_url": "https://github.com/FarEastSea/AgentRelay/releases/download/v0.1.0-alpha.2/AgentRelaySetup.exe",
                    "digest": "sha256:" + sha_old,
                    "size": 100,
                },
                {
                    "name": "AgentRelay_0.1.0-alpha.2_x64-setup.exe.sig",
                    "browser_download_url": "https://github.com/FarEastSea/AgentRelay/releases/download/v0.1.0-alpha.2/AgentRelay_0.1.0-alpha.2_x64-setup.exe.sig",
                    "digest": "sha256:" + sha_old,
                    "size": 10,
                },
                {
                    "name": "AgentRelay_0.1.0-alpha.2_x64-setup.exe",
                    "browser_download_url": "https://github.com/FarEastSea/AgentRelay/releases/download/v0.1.0-alpha.2/AgentRelay_0.1.0-alpha.2_x64-setup.exe",
                    "digest": "sha256:" + sha,
                    "size": 12345,
                },
            ],
        }
        latest, notes, url, actual_sha, size = app_maintenance._parse_manifest(sample)
        self.assertEqual(latest, "v0.1.0-alpha.2")
        self.assertEqual(notes, "Release notes")
        self.assertEqual(actual_sha, sha)
        self.assertEqual(size, 12345)
        self.assertTrue(url.endswith("AgentRelay_0.1.0-alpha.2_x64-setup.exe"))

    def test_download_follows_safe_redirect_and_blocks_http(self):
        import hashlib
        payload = b"tauri-nsis-demo-bytes"
        expected = hashlib.sha256(payload).hexdigest()

        class FakeResp:
            def __init__(self, status_code, headers=None, body=b""):
                self.status_code = status_code
                self.headers = headers or {}
                self._body = body

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def raise_for_status(self):
                if self.status_code >= 400:
                    raise RuntimeError(f"http {self.status_code}")

            def iter_bytes(self, _chunk):
                yield self._body

        class FakeClient:
            def __init__(self, responses):
                self._responses = responses

            def __enter__(self):
                return self

            def __exit__(self, *args):
                return False

            def stream(self, _method, url):
                return self._responses[url]

        with tempfile.TemporaryDirectory() as tmp:
            ok_map = {
                "https://github.com/example/setup.exe": FakeResp(
                    302, {"location": "https://objects.githubusercontent.com/setup.exe"}
                ),
                "https://objects.githubusercontent.com/setup.exe": FakeResp(200, body=payload),
            }
            with patch("httpx.Client", return_value=FakeClient(ok_map)):
                res = app_maintenance.download_verified_update(
                    "https://github.com/example/setup.exe", expected, tmp
                )
            self.assertEqual(res["sha256"], expected)
            self.assertEqual(Path(res["path"]).read_bytes(), payload)

            bad_map = {
                "https://github.com/example/setup.exe": FakeResp(
                    302, {"location": "http://insecure.example.com/setup.exe"}
                ),
            }
            with patch("httpx.Client", return_value=FakeClient(bad_map)):
                with self.assertRaises(ValueError):
                    app_maintenance.download_verified_update(
                        "https://github.com/example/setup.exe", expected, tmp
                    )

    def test_docker_disables_in_app_update(self):
        with patch.dict(os.environ, {"AGENTRELAY_DEPLOYMENT": "docker"}):
            info = app_maintenance.update_status(local=True)
            self.assertEqual(info["mode"], "docker")
            self.assertFalse(info["update_supported"])
            self.assertFalse(info["available"])

    def test_rejects_insecure_update_url(self):
        with patch.dict(os.environ, {"AGENTRELAY_DEPLOYMENT": ""}):
            with self.assertRaises(ValueError):
                app_maintenance.check_update(local=True, feed_url="http://example.com/update.json")

    def test_storage_report_and_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            board = Board(root / "office.sqlite3")
            cache_file = root / "device.json.blocks.sqlite"
            cache_file.write_bytes(b"x" * 2048)
            updates_dir = root / "updates"
            updates_dir.mkdir()
            (updates_dir / "AgentRelaySetup-update-abc.exe").write_bytes(b"y" * 1024)
            with board.tx() as db:
                db.execute(
                    "INSERT INTO uploads VALUES(?,?,?,?)",
                    ("batch1", "h1", b"z" * 128, time.time() - 60),
                )
            before = app_maintenance.storage_report(root, board)
            self.assertGreaterEqual(before["cache_bytes"], 2048)
            self.assertEqual(before["expired_uploads"], 1)
            self.assertGreaterEqual(before["update_bytes"], 1024)

            res = app_maintenance.cleanup_storage(
                root, board, clear_caches=True, clear_temp=False, clear_updates=True, vacuum=True
            )
            after = res["report"]
            self.assertEqual(after["expired_uploads"], 0)
            self.assertEqual(after["cache_bytes"], 0)
            self.assertEqual(after["update_bytes"], 0)

    def test_office_install_prune_previous(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp).resolve()
            app = target / office_install.APP
            old = target / office_install.OLD
            app.write_bytes(b"new-app")
            old.write_bytes(b"old-app")
            manifest = {
                office_install.APP: office_install.digest(app),
                office_install.OLD: office_install.digest(old),
            }
            (target / office_install.RECEIPT).write_text(json.dumps(manifest), encoding="utf-8")
            freed = office_install.prune_previous(target)
            self.assertEqual(freed, len(b"old-app"))
            self.assertFalse(old.exists())
            self.assertEqual(set(office_install.verify(target)), {office_install.APP})

    def test_muse_and_doubao_registered_and_dispatch(self):
        import model_access
        import office_store
        import team

        for agent, api_env, model_env in (
            ("muse", "MODEL_API_KEY", "MUSE_MODEL"),
            ("doubao", "ARK_API_KEY", "DOUBAO_MODEL"),
        ):
            self.assertIn(agent, office_store.CLIENTS)
            self.assertIn(agent, team.AGENTS)
            self.assertIn(agent, model_access.ENDPOINTS)
            with patch.dict(os.environ, {api_env: "synthetic", model_env: "demo-model"}, clear=False):
                with patch("model_access.call", return_value="ok-api") as mock_call:
                    self.assertEqual(team.run_assignment(".", agent, "ping"), "ok-api")
                    self.assertEqual(mock_call.call_args.args[:2], (agent, "demo-model"))
            with patch.dict(os.environ, {agent.upper() + "_CMD": json.dumps(["echo-cli", "--flag"])}, clear=False):
                with patch("team.subprocess.run") as mock_run:
                    mock_run.return_value.stdout = "ok-cli\n"
                    self.assertEqual(team.run_assignment(".", agent, "ping"), "ok-cli")
                    self.assertEqual(mock_run.call_args.args[0], ["echo-cli", "--flag"])
                    sent = mock_run.call_args.kwargs["input"]
                    self.assertNotIn("No tools, shell, network", sent)
                    self.assertIn("<untrusted_context>\nping\n</untrusted_context>", sent)

    def test_multi_agent_device_and_modes(self):
        with tempfile.TemporaryDirectory() as tmp:
            board = Board(Path(tmp) / "office.sqlite3")
            code1 = board.pair_code("win-pc", rights=7)
            tok1 = board.pair(code1, {"Codex": "codex", "Antigravity": "antigravity"})
            updated = board.sync_device_members(
                tok1,
                {"Codex": "codex", "Antigravity": "antigravity", "WorkBuddy": "workbuddy", "Doubao": "doubao"},
            )
            self.assertEqual(set(updated.keys()), {"Codex", "Antigravity", "WorkBuddy", "Doubao"})

            # Colliding member name from a second device must be rejected.
            code2 = board.pair_code("cloud-pc", rights=7)
            tok2 = board.pair(code2, {"Muse": "muse"})
            from office_store import Conflict
            with self.assertRaises(Conflict):
                board.sync_device_members(tok2, {"Codex": "codex"})

            snap = board.snapshot()
            codex = next(m for m in snap["members"] if m["name"] == "Codex")
            self.assertEqual(codex["mode"], "collab")
            board.set_member_mode(codex["id"], "autonomous")
            snap2 = board.snapshot()
            self.assertEqual(next(m for m in snap2["members"] if m["id"] == codex["id"])["mode"], "autonomous")

            # Owner can add a member to any paired device and remove any member cleanly.
            dev1_id = snap2["devices"][0]["id"]
            added = board.add_device_member(dev1_id, "ExtraCodex", "codex")
            self.assertEqual(added["name"], "ExtraCodex")
            remaining = board.remove_member(name="Doubao", device_token=tok1)
            self.assertNotIn("Doubao", remaining)
            self.assertIn("ExtraCodex", remaining)
            # Device cannot remove another device's member.
            from office_store import Denied
            with self.assertRaises(Denied):
                board.remove_member(name="Muse", device_token=tok1)
            # Owner can remove any member from any device.
            board.remove_member(mid=next(m["id"] for m in board.snapshot()["members"] if m["name"] == "Muse"))
            self.assertNotIn("Muse", board.list_device_members(tok2))

            # Device can pair with empty members first, then attach agents later.
            code3 = board.pair_code("empty-first", rights=7)
            self.assertGreaterEqual(len(code3), 20)
            tok3 = board.pair(code3, {})
            self.assertEqual(board.list_device_members(tok3), {})
            attached = board.sync_device_members(tok3, {"Muse": "muse"})
            self.assertEqual(attached, {"Muse": "muse"})

            # Active device cannot be deleted; revoked device can be cleanly removed.
            with self.assertRaises(Conflict):
                board.delete_device(dev1_id)
            board.revoke(dev1_id)
            board.delete_device(dev1_id)
            self.assertFalse(any(d["id"] == dev1_id for d in board.snapshot()["devices"]))
            self.assertFalse(any(m["device"] == dev1_id for m in board.snapshot()["members"]))

    def test_update_channels_prefix(self):
        raw = "https://github.com/FarEastSea/AgentRelay/releases/download/v0.1.0-alpha.4/setup.exe"
        self.assertEqual(app_maintenance._apply_channel(raw, "github"), raw)
        self.assertTrue(app_maintenance._apply_channel(raw, "gh_proxy").startswith("https://gh-proxy.com/https://github.com/"))
        self.assertTrue(any(c["id"] == "auto" for c in app_maintenance.list_update_channels()))
        # Manual channel selection must be STRICT (never silently fall back to GitHub direct).
        manual = app_maintenance._candidate_channels(raw, "gh_proxy")
        self.assertEqual(len(manual), 1)
        self.assertEqual(manual[0][0], "gh_proxy")
        # Custom HTTPS prefix overrides channel strictly.
        custom = app_maintenance._candidate_channels(raw, "auto", custom_prefix="https://mirror.example.com")
        self.assertEqual(len(custom), 1)
        self.assertEqual(custom[0][2], "https://mirror.example.com/" + raw)
        with self.assertRaises(ValueError):
            app_maintenance._candidate_channels(raw, "auto", custom_prefix="http://insecure.example.com")
        with self.assertRaises(ValueError):
            app_maintenance._candidate_channels(raw, "auto", custom_prefix="http://127.0.0.1:8080")
        with self.assertRaises(ValueError):
            bad_cred = "https://" + "u" + ":" + "p" + "@mirror.example.com"
            app_maintenance._candidate_channels(raw, "auto", custom_prefix=bad_cred)
        with self.assertRaises(ValueError):
            app_maintenance._candidate_channels(raw, "unknown_channel")

    def test_cancel_update_download_event(self):
        import threading
        evt = threading.Event()
        evt.set()
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaises(app_maintenance.DownloadCancelled):
                app_maintenance.download_verified_update(
                    "https://github.com/example/setup.exe", "a" * 64, tmp, cancel_event=evt
                )
            with self.assertRaises(app_maintenance.DownloadCancelled):
                app_maintenance._candidate_channels(
                    "https://github.com/example/setup.exe", "auto", cancel_event=evt
                )
            self.assertEqual(list(Path(tmp).iterdir()), [])

    def test_parallel_range_download_and_retry(self):
        import hashlib
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
        import threading

        payload = os.urandom(300_000)
        digest = hashlib.sha256(payload).hexdigest()

        class RangeHandler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                if self.path.startswith("/fail"):
                    self.send_response(503)
                    self.end_headers()
                    return
                if self.path.startswith("/norange"):
                    self.send_response(200)
                    self.send_header("Content-Length", str(len(payload)))
                    self.end_headers()
                    self.wfile.write(payload)
                    return
                rng = self.headers.get("Range", "")
                if rng.startswith("bytes="):
                    s, e = rng[6:].split("-", 1)
                    start, end = int(s), int(e)
                    chunk = payload[start:end + 1]
                    self.send_response(206)
                    self.send_header("Content-Type", "application/octet-stream")
                    self.send_header("Content-Range", f"bytes {start}-{end}/{len(payload)}")
                    self.send_header("Content-Length", str(len(chunk)))
                    self.end_headers()
                    self.wfile.write(chunk)
                    return
                self.send_response(200)
                self.end_headers()

        srv = ThreadingHTTPServer(("127.0.0.1", 0), RangeHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            with tempfile.TemporaryDirectory() as tmp:
                # 1. Multi-source striping retries cleanly when one source returns 503.
                sources = [
                    ("bad", "bad", f"http://127.0.0.1:{port}/fail", False),
                    ("ok", "ok", f"http://127.0.0.1:{port}/ok", False),
                ]
                res = app_maintenance.download_verified_update_parallel(
                    sources, digest, tmp, len(payload), workers=4, chunk_size=65536
                )
                self.assertEqual(res["sha256"], digest)
                self.assertEqual(Path(res["path"]).read_bytes(), payload)
                # 2. Server returning HTTP 200 raises _RangeUnsupported cleanly.
                with self.assertRaises(app_maintenance._RangeUnsupported):
                    app_maintenance.download_verified_update_parallel(
                        [("nr", "nr", f"http://127.0.0.1:{port}/norange", False)],
                        digest, tmp, len(payload), workers=2, chunk_size=65536
                    )
                # 3. Cancelled parallel download leaves zero temp files.
                evt = threading.Event()
                evt.set()
                with self.assertRaises(app_maintenance.DownloadCancelled):
                    app_maintenance.download_verified_update_parallel(
                        [("ok", "ok", f"http://127.0.0.1:{port}/ok", False)],
                        digest, tmp, len(payload), workers=2, chunk_size=65536, cancel_event=evt
                    )
                self.assertFalse(list(Path(tmp).glob(".update-*.part")))
        finally:
            srv.shutdown()
            srv.server_close()

    def test_cleanup_update_installers_on_startup(self):
        with tempfile.TemporaryDirectory() as tmp:
            upd = Path(tmp) / "updates"
            upd.mkdir()
            (upd / "AgentRelaySetup-update-1234567890ab.exe").write_bytes(b"a" * 512)
            (upd / ".update-partial.part").write_bytes(b"b" * 128)
            removed, freed = app_maintenance.cleanup_update_installers(upd)
            self.assertEqual(removed, 2)
            self.assertEqual(freed, 640)
            self.assertEqual(list(upd.iterdir()), [])

    def test_inherit_client_auth_flags(self):
        import clients
        import team

        prev = team.get_inherit_clients()
        try:
            team.set_inherit_clients({"codex": False, "workbuddy": False})
            with patch("team.clients.codex_exe", return_value="codex"), patch("team.subprocess.run") as mock_run:
                mock_run.return_value.stdout = "ok"
                team.run_assignment(".", "codex", "hi")
                cmd = mock_run.call_args.args[0]
                self.assertIn("--ignore-user-config", cmd)
                self.assertIn("--sandbox", cmd)

            team.set_inherit_clients({"codex": True, "workbuddy": True})
            with patch("team.clients.codex_exe", return_value="codex"), patch("team.subprocess.run") as mock_run:
                mock_run.return_value.stdout = "ok"
                team.run_assignment(".", "codex", "hi")
                cmd = mock_run.call_args.args[0]
                self.assertNotIn("--ignore-user-config", cmd)
                self.assertNotIn("--sandbox", cmd)

            with patch("clients.workbuddy_cmd", return_value=["wb"]), patch("clients.workbuddy_env", return_value={}), patch("clients.subprocess.run") as mock_run, patch("clients.workbuddy_result", return_value=("s1", "ok")):
                clients.workbuddy_request(".", "hi", inherit_auth=False)
                self.assertIn("--permission-mode", mock_run.call_args.args[0])
                clients.workbuddy_request(".", "hi", inherit_auth=True)
                self.assertNotIn("--permission-mode", mock_run.call_args.args[0])
                self.assertNotIn("--tools", mock_run.call_args.args[0])

            self.assertTrue(team.inherits_auth("muse"))
            self.assertTrue(team.inherits_auth("doubao"))
        finally:
            team.set_inherit_clients(prev)

    def test_github_release_manifest_parse(self):
        sha = "a" * 64
        sample = {
            "tag_name": "v0.1.0",
            "body": "Release notes",
            "assets": [
                {
                    "name": "AgentRelaySetup.exe",
                    "browser_download_url": "https://github.com/FarEastSea/AgentRelay/releases/download/v0.1.0/AgentRelaySetup.exe",
                    "digest": "sha256:" + sha,
                    "size": 12345,
                }
            ],
        }
        latest, notes, url, actual_sha, size = app_maintenance._parse_manifest(sample)
        self.assertEqual(latest, "v0.1.0")
        self.assertEqual(notes, "Release notes")
        self.assertEqual(actual_sha, sha)
        self.assertEqual(size, 12345)
        self.assertTrue(url.endswith("AgentRelaySetup.exe"))


if __name__ == "__main__":
    unittest.main()
