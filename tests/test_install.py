import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import settings
import integration
from manager import Manager
from edit_scope import FileSet
import deployment


class InstallTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.source = self.base/"package"
        self.target = self.base/"program"
        self.source.mkdir()
        for name in ("AgentRelayHost.exe","AgentRelay.exe"):
            (self.source/name).write_bytes(b"test")
        env = patch.dict(os.environ,CODEX_HOME=str(self.base/"codex"),AGENTRELAY_HOME=str(self.base/"data"))
        env.start()
        self.addCleanup(env.stop)
        self.project = self.base/"workspace"
        self.project.mkdir()
        self.config = integration.codex_home()/"config.toml"
        self.config.parent.mkdir()
        self.original = ('[projects.'+json.dumps(str(self.project))+']\ntrust_level="trusted"\n').encode()
        self.config.write_bytes(self.original)

    def test_automatic(self):
        manager = Manager()
        self.assertEqual(settings.limit(),8)
        with self.assertRaises(ValueError):
            settings.require_trusted(self.project)
        manager.configure(True,0)
        self.assertEqual(settings.limit(),0)
        self.assertIn(str(self.project),manager.snapshot()["projects"])
        self.assertEqual(list(self.project.iterdir()),[])
        settings.require_trusted(self.project)
        with self.assertRaises(ValueError):
            settings.require_trusted(self.source)
        names = [f"x{i}.py" for i in range(25)]
        FileSet(self.project,[],names,limit=settings.limit())
        manager.configure(False,8)
        with self.assertRaises(ValueError):
            FileSet(self.project,[],names)
        self.assertEqual(self.config.read_bytes(),self.original)

    def test_install_uninstall(self):
        deployment.install(self.source,self.target)
        deployment.install(self.source,self.target)
        integration.update(None,"enable",executable=self.target/"AgentRelayHost.exe")
        data = self.target/"user-data"
        data.mkdir()
        (data/"file-limit.json").write_text("0")
        with self.config.open("ab") as f:
            f.write(b"[extra]\nvalue=true\n")
        deployment.uninstall(self.source,self.target)
        self.assertEqual(self.config.read_bytes(),self.original+b"[extra]\nvalue=true\n")
        self.assertFalse(self.target.exists())
        deployment.uninstall(self.source,self.target)

    def test_conflict(self):
        deployment.install(self.source,self.target)
        (self.target/"notes.txt").write_text("keep")
        with self.assertRaises(ValueError):
            deployment.uninstall(self.source,self.target)
        self.assertTrue((self.target/"notes.txt").exists())

    def test_preserve(self):
        deployment.install(self.source,self.target)
        data = self.target/"user-data"
        data.mkdir()
        (data/"file-limit.json").write_text("0")
        deployment.uninstall(self.source,self.target,True)
        self.assertTrue((self.base/"AgentRelay-history/file-limit.json").exists())
