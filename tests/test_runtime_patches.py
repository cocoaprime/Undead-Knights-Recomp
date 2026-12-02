# SPDX-License-Identifier: GPL-3.0-or-later
"""Dependency patches must preserve unknown local work and reject altered patches."""

import difflib
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from runtime_patches import apply_runtime_patches, sha256


class RuntimePatchTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.root = Path(self.temporary.name)
        self.framework, self.patches = self.root / "source", self.root / "patches"
        self.framework.mkdir()
        self.patches.mkdir()
        self.target = self.framework / "fixture.c"
        self.before, self.after = b"one\ntwo\nthree\n", b"one\nchanged\nthree\n"
        self.target.write_bytes(self.before)
        delta = "".join(difflib.unified_diff(self.before.decode().splitlines(True),
                                           self.after.decode().splitlines(True),
                                           fromfile="a/fixture.c", tofile="b/fixture.c")).encode()
        (self.patches / "fix.patch").write_bytes(delta)
        self.entry = {"source": "fixture.c", "patch": "fix.patch", "patch_sha256": sha256(delta),
                      "base_sha256": sha256(self.before), "result_sha256": sha256(self.after)}
        self.write_manifest()

    def tearDown(self):
        self.temporary.cleanup()

    def write_manifest(self):
        (self.patches / "manifest.json").write_text(json.dumps({"patches": [self.entry]}))

    def test_fresh_and_repeated_application(self):
        apply_runtime_patches(self.framework, self.patches)
        self.assertEqual(self.target.read_bytes(), self.after)
        apply_runtime_patches(self.framework, self.patches)
        self.assertEqual(self.target.read_bytes(), self.after)

    def test_unknown_source_is_preserved(self):
        self.target.write_bytes(b"unrelated local work\n")
        with self.assertRaisesRegex(ValueError, "unreviewed changes"):
            apply_runtime_patches(self.framework, self.patches)
        self.assertEqual(self.target.read_bytes(), b"unrelated local work\n")

    def test_tampered_patch_is_rejected(self):
        (self.patches / "fix.patch").write_bytes(b"altered patch")
        with self.assertRaisesRegex(ValueError, "content differs"):
            apply_runtime_patches(self.framework, self.patches)
        self.assertEqual(self.target.read_bytes(), self.before)

    def test_source_path_escape_is_rejected(self):
        self.entry["source"] = "../outside.c"
        self.write_manifest()
        with self.assertRaisesRegex(ValueError, "escapes dependency"):
            apply_runtime_patches(self.framework, self.patches)


if __name__ == "__main__":
    unittest.main()
