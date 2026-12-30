import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
import settings
import resident
import integration


class DesktopTests(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name).resolve()
        self.project = self.root/"demo"
        self.project.mkdir()
        env = patch.dict(os.environ,AGENTRELAY_HOME=str(self.root/"data"),CODEX_HOME=str(self.root/"codex"))
        env.start()
        self.addCleanup(env.stop)

    def test_workspace(self):
        msg = dict(op="list",project=str(self.project),args={})
        with self.assertRaises(ValueError):
            resident.dispatch(msg)
        settings.approve(str(self.project),True)
        self.assertFalse(resident.dispatch(msg)["tasks"])
        with self.assertRaises(ValueError):
            resident.dispatch(dict(msg,automatic=True))
        settings.approve(str(self.project),False)
        self.assertFalse(settings.approved())
        with self.assertRaises(ValueError):
            resident.dispatch(msg)

    @unittest.skipUnless(os.name=="nt","Windows pipe")
    def test_resident(self):
        svc = resident.Resident()
        svc.start()
        try:
            self.assertTrue(resident.request("ping")["running"])
            settings.approve(self.project,True)
            msg = dict(project=str(self.project),args={})
            self.assertEqual(resident.request("list",**msg)["tasks"],[])
            self.assertIn("error",resident.request("list",**dict(msg,project=str(self.root))))
            self.assertTrue(resident.request("show")["running"])
            self.assertTrue(svc.raise_window.is_set())
        finally:
            svc.close()
        self.assertFalse((settings.home()/"resident.key").exists())
