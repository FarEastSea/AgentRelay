import tempfile
import unittest
from pathlib import Path
from edit_scope import EditScope


class EditTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.project = Path(tmp.name).resolve()
        self.file = self.project/"test.py"
        self.file.write_bytes(b"x = 0\r\n")
        self.scope = EditScope(self.project,"test.py")
        self.raw = dict(Path=str(self.file),Target="x = 0",Replacement="x = 1")
        self.tool = dict(kind="edit",name="edit_file",rawInput=self.raw)

    def test_verified(self):
        self.assertTrue(self.scope.allow(self.tool))
        self.assertFalse(self.scope.allow(self.tool))
        self.file.write_bytes(b"x = 1\r\n")
        result = self.scope.verify()
        self.assertEqual(result["edits"],1)
        self.assertNotEqual(result["before"],result["after"])
        with self.assertRaises(ValueError):
            EditScope(self.project,"test.py",result["before"])

    def test_corruption(self):
        self.assertTrue(self.scope.allow(self.tool))
        self.file.write_bytes(b"wrong")
        with self.assertRaises(ValueError):
            self.scope.verify()

    def test_batch(self):
        self.tool["rawInput"] = dict(Path=str(self.file),Edits=[
            dict(Target="0",Replacement="25"),dict(Target="x",Replacement="price")])
        self.assertTrue(self.scope.allow(self.tool))
        self.file.write_bytes(b"price = 25\r\n")
        self.assertEqual(self.scope.verify()["edits"],2)

    def test_invalid_batch_is_atomic(self):
        for old in ("x","missing"):
            self.tool["rawInput"] = dict(Path=str(self.file),Edits=[
                dict(Target="x = 0",Replacement="value"),dict(Target=old,Replacement="price")])
            self.assertFalse(self.scope.allow(self.tool))
            self.assertEqual(self.scope.verify()["edits"],0)

    def test_wrong_tool(self):
        for changes in (dict(kind="execute"),dict(name="write_file"),dict(rawInput={**self.raw,"Extra":1}),
                        dict(rawInput={**self.raw,"Path":str(self.file.parent/"other.py")})):
            self.assertFalse(self.scope.allow({**self.tool,**changes}))

    def test_external(self):
        self.file.write_bytes(b"x = 0\nuser edit")
        self.assertFalse(self.scope.allow(self.tool))

    def test_paths(self):
        for relative in ("../test.py",".codex/test.py","../secret","test.py:foo.py",str(self.file)):
            with self.assertRaises(ValueError):
                EditScope(self.project,relative)
    def test_hardlink(self):
        try:
            (self.project/"other.py").hardlink_to(self.file)
        except PermissionError:
            self.skipTest("File system prevents hard link creation")
        with self.assertRaises(ValueError):
            EditScope(self.project,"other.py")
