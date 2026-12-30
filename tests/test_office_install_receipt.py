import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import office_install


class TestVerifyReceipt(unittest.TestCase):
    def test_valid_receipt(self):
        mock_bytes = b"mock-office-app-bytes"
        expected = {office_install.APP: hashlib.sha256(mock_bytes).hexdigest()}
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp).resolve()
            (target / office_install.APP).write_bytes(mock_bytes)
            (target / office_install.RECEIPT).write_text(
                json.dumps(expected), encoding="utf-8"
            )
            self.assertEqual(office_install.verify(target), expected)


if __name__ == "__main__":
    unittest.main()
