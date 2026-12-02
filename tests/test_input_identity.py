# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic identity/cache tests supporting BASE-01; no game fixture is included."""

import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from input_identity import fingerprint, read_pin, verify_input, verify_package_assets, verify_package_inputs


class InputGuardTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.iso = self.root / "fixture.iso"
        self.iso.write_bytes(b"synthetic disc fixture")
        self.decrypted = self.root / "decrypted"
        self.decrypted.mkdir()
        self.elf = self.decrypted / "EBOOT.elf"
        self.elf.write_bytes(b"synthetic executable")
        self.pin = self.root / "input.json"
        self.record = {"format": "undead-knights-private-input-v1", "iso": fingerprint(self.iso),
                       "plain_files": {"EBOOT.elf": fingerprint(self.elf)}}
        self.pin.write_text(json.dumps(self.record))

    def test_identical_image_at_another_path_is_accepted(self):
        relocated = self.root / "different path.iso"
        relocated.write_bytes(self.iso.read_bytes())
        self.assertEqual(verify_input(relocated, self.pin, self.decrypted), self.record)

    def test_same_length_change_with_same_metadata_is_rejected(self):
        self.iso.write_bytes(b"S" + self.iso.read_bytes()[1:])
        with self.assertRaisesRegex(ValueError, "INPUT_IDENTITY_MISMATCH: game image"):
            verify_input(self.iso, self.pin, self.decrypted)

    def test_truncated_input_is_rejected(self):
        self.iso.write_bytes(b"truncated")
        with self.assertRaisesRegex(ValueError, "INPUT_IDENTITY_MISMATCH"):
            verify_input(self.iso, self.pin, self.decrypted)

    def test_stale_decrypted_cache_is_rejected(self):
        self.elf.write_bytes(b"wrong executable")
        with self.assertRaisesRegex(ValueError, "decrypted EBOOT.elf"):
            verify_input(self.iso, self.pin, self.decrypted)

    def test_missing_pin_is_not_automatically_trusted(self):
        self.pin.unlink()
        with self.assertRaisesRegex(ValueError, "pin-input"):
            verify_input(self.iso, self.pin, self.decrypted)

    def test_malformed_pin_is_rejected(self):
        self.record["iso"]["sha256"] = "not a hash"
        self.pin.write_text(json.dumps(self.record))
        with self.assertRaisesRegex(ValueError, "Malformed"):
            read_pin(self.pin)

    def test_incomplete_pin_is_rejected(self):
        self.pin.write_text(json.dumps({"format": self.record["format"]}))
        with self.assertRaisesRegex(ValueError, "Malformed"):
            read_pin(self.pin)

    def test_package_from_another_input_is_rejected(self):
        package = {"inputs": {"executable": {"sha256": "0" * 64}, "modules": []}}
        with self.assertRaisesRegex(ValueError, "package was built from another"):
            verify_package_inputs(package, self.record)

    def test_extra_module_is_rejected(self):
        package = {"inputs": {"executable": {"sha256": self.record["plain_files"]["EBOOT.elf"]["sha256"]},
                               "modules": [{"name": "unexpected.prx", "sha256": "0" * 64}]}}
        with self.assertRaisesRegex(ValueError, "package was built from another"):
            verify_package_inputs(package, self.record)

    def test_corrupted_game_image_is_rejected(self):
        package = self.root / "package"
        package.mkdir()
        metadata = {"executable": {"path": "fixture.exe"}, "inputs": {"modules": []}}
        for name in ("package.json", "fixture.exe", "fixture_image.bin"):
            (package / name).write_bytes(b"fixture asset")
        completion = {"status": "complete", "artifacts": [
            {"path": p.name, "sha256": fingerprint(p)["sha256"]} for p in package.iterdir()]}
        (package / "completion-manifest.json").write_text(json.dumps(completion))
        (package / "fixture_image.bin").write_bytes(b"corrupted game image")
        with self.assertRaisesRegex(ValueError, "PACKAGE_ASSET_MISMATCH: fixture_image.bin"):
            verify_package_assets(package, metadata)

    def test_complete_synthetic_package_is_accepted(self):
        package = self.root / "package"
        package.mkdir()
        for name in ("package.json", "fixture.exe", "fixture_image.bin"):
            (package / name).write_bytes(b"synthetic asset " + name.encode())
        executable_hash = fingerprint(package / "fixture.exe")["sha256"]
        metadata = {"executable": {"path": "fixture.exe", "sha256": executable_hash}, "inputs": {"modules": []}}
        (package / "completion-manifest.json").write_text(json.dumps({"status": "complete", "artifacts": [
            {"path": p.name, "sha256": fingerprint(p)["sha256"]} for p in package.iterdir()]}))
        verify_package_assets(package, metadata)

    def test_outside_package_asset_is_rejected(self):
        package = self.root / "package"
        package.mkdir()
        (package / "package.json").write_bytes(b"fixture")
        (package / "completion-manifest.json").write_text(json.dumps({"status": "complete", "artifacts": [
            {"path": "package.json", "sha256": fingerprint(package / "package.json")["sha256"]}]}))
        with self.assertRaisesRegex(ValueError, "escaped"):
            verify_package_assets(package, {"executable": {"path": "../other.exe"}, "inputs": {"modules": []}})


if __name__ == "__main__":
    unittest.main()
