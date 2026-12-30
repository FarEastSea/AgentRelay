import hashlib
import json
import tempfile
import unittest
from pathlib import Path

import office_install


class TestModifiedInstallation(unittest.TestCase):
    def test_verify_preserves_modified_app_and_receipt(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp).resolve()
            app = target / office_install.APP
            receipt = target / office_install.RECEIPT
            original = b'original mock app'
            modified = b'modified mock app'
            app.write_bytes(original)
            original_digest = hashlib.sha256(original).hexdigest()
            receipt_json = json.dumps({office_install.APP: original_digest})
            receipt.write_text(receipt_json, encoding='utf-8')
            app.write_bytes(modified)

            with self.assertRaises(ValueError) as raised:
                office_install.verify(target)
            self.assertEqual(app.read_bytes(), modified)
            self.assertEqual(receipt.read_bytes(), receipt_json.encode('utf-8'))
            self.assertEqual(
                str(raised.exception), 'Modified installation, preserving files'
            )
