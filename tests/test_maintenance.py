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
