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
        self.assertFalse(app_maintenance.is_newer("0.2.0-preview", "0.2.0-preview"))
        self.assertFalse(app_maintenance.is_newer("0.1.9", "0.2.0-preview"))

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
            with patch.dict(os.environ, {agent.upper() + "_CMD": json.dumps(["echo-cli"]), agent.upper() + "_FULL_RUNTIME": "1"}, clear=False):
                with patch("team.subprocess.run") as mock_run:
                    mock_run.return_value.stdout = "ok-full\n"
                    self.assertEqual(team.run_assignment(".", agent, "ping"), "ok-full")
                    self.assertEqual(mock_run.call_args.kwargs["input"], "ping")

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
