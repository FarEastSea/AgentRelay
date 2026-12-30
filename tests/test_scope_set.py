from pathlib import Path
import tempfile
import unittest

from edit_scope import FileSet


class ScopeSetTests(unittest.TestCase):
    def test_prepare_and_cleanup(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            existing = root / "old.py"
            existing.write_text("x = 1\n", encoding="utf-8")
            target = root / "new.py"
            scope = FileSet(root, ["old.py"], ["new.py"])
            scope.prepare("test-key")
            self.assertTrue(target.exists())
            scope.cleanup()
            self.assertFalse(target.exists())
            self.assertEqual(existing.read_text(encoding="utf-8"), "x = 1\n")

    def test_reject_existing_and_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "old.py").write_text("x = 1\n", encoding="utf-8")
            cases = [
                (["old.py"], ["old.py"]),
                ([], ["old.py"]),
                (["old.py", "old.py"], []),
                ([], ["new.py", "new.py"]),
            ]
            for existing, new in cases:
                with self.subTest(existing=existing, new=new):
                    with self.assertRaises(ValueError):
                        FileSet(root, existing, new).prepare("test-key")
