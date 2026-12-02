# SPDX-License-Identifier: GPL-3.0-or-later
import sys
from pathlib import Path
import unittest
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit_release as a


class AuditTests(unittest.TestCase):
    def test_sensitive_data_is_refused_without_echoing_it(self):
        for value in (("gh" + "p_" + "a" * 32).encode(),
                      ("C:" + "\\Users\\Example\\secret").encode(),
                      ("-----BEGIN " + "PRIVATE KEY-----").encode(),
                      b"https://" + b"example:password@" + b"example.invalid"):
            self.assertTrue(a.scan("tools/example.py", value))

    def test_public_hashes_and_synthetic_source_are_accepted(self):
        self.assertEqual(a.scan("installer/compatibility.json", b'{"sha256":"' + b"f" * 64 + b'"}'), [])

    def test_binary_and_escaping_names_refused(self):
        self.assertIn("binary-or-oversized-source", a.scan("tools/x.py", b"a\0b"))
        self.assertIn("unsafe-path", a.scan("../x", b"text"))


if __name__ == "__main__":
    unittest.main()
