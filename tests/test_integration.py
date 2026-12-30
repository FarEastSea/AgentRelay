from pathlib import Path
import tempfile
import unittest
import integration


class Registration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.config = self.root/".codex/config.toml"

    def edit(self,action):
        return integration.update(self.root,action)

    def test_clean(self):
        self.assertEqual(self.edit("status"),"disabled")
        self.edit("enable")
        self.assertEqual(self.edit("enable"),"enabled")
        self.edit("disable")
        self.assertFalse(self.config.parent.exists())

    def test_later_edits(self):
        self.config.parent.mkdir()
        raw = b'# original\r\n[abc]\r\na = "x"'
        self.config.write_bytes(raw)
        self.edit("enable")
        self.edit("disable")
        self.assertEqual(self.config.read_bytes(),raw)
        self.edit("enable")
        more = b'[other]\na = 1\n'
        self.config.write_bytes(self.config.read_bytes()+more)
        self.edit("disable")
        self.assertEqual(self.config.read_bytes(),raw+b"\n"+more)

    def test_conflict(self):
        self.edit("enable")
        raw = self.config.read_bytes().replace(b"240",b"241")
        self.config.write_bytes(raw)
        with self.assertRaises(ValueError):
            self.edit("disable")
        self.assertEqual(self.config.read_bytes(),raw)
