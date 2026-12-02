# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic persistence/isolation tests supporting BASE-03, not game save acceptance."""

from pathlib import Path
import json
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from save_profiles import backup_before_launch, save_inventory, use_profile, validate_name
from input_identity import fingerprint


class SaveProfilesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.pin = {"metadata": {"disc_id": "FIXTURE01"}, "iso": {"sha256": "1" * 64}}

    def test_save_survives_two_launch_bindings(self):
        with use_profile(self.root, "save-check", self.pin) as saves:
            first = saves
            (saves / "synthetic.sav").write_bytes(b"known fixture progress")
        with use_profile(self.root, "save-check", self.pin) as saves:
            self.assertEqual(saves, first)
            self.assertEqual((saves / "synthetic.sav").read_bytes(), b"known fixture progress")

    def test_normal_saves_and_other_profiles_untouched(self):
        normal = self.root / "build/data/savedata"
        normal.mkdir(parents=True)
        (normal / "user.sav").write_bytes(b"user's existing save")
        with use_profile(self.root, "first", self.pin) as saves:
            (saves / "test.sav").write_bytes(b"first test")
        with use_profile(self.root, "second", self.pin) as saves:
            self.assertEqual(save_inventory(saves), {})
        self.assertEqual((normal / "user.sav").read_bytes(), b"user's existing save")

    def test_other_input_cannot_reuse_profile(self):
        with use_profile(self.root, "save-check", self.pin):
            pass
        other = {"metadata": self.pin["metadata"], "iso": {"sha256": "2" * 64}}
        with self.assertRaisesRegex(ValueError, "another input"):
            with use_profile(self.root, "save-check", other):
                self.fail("Wrong input was allowed")

    def test_concurrent_writers_are_refused_and_lock_releases(self):
        with use_profile(self.root, "save-check", self.pin):
            with self.assertRaisesRegex(ValueError, "already in use"):
                with use_profile(self.root, "save-check", self.pin):
                    self.fail("Concurrent writer allowed")
        with use_profile(self.root, "save-check", self.pin):
            pass

    def test_lock_releases_on_error(self):
        with self.assertRaisesRegex(RuntimeError, "fixture failure"):
            with use_profile(self.root, "save-check", self.pin):
                raise RuntimeError("fixture failure")
        with use_profile(self.root, "save-check", self.pin):
            pass

    def test_invalid_names_are_refused(self):
        for value in ("../normal", "C:\\saves", "test/profile", "CON", "con", ".", "test."):
            with self.subTest(value=value), self.assertRaises(ValueError):
                validate_name(value)

    def test_junction_is_refused(self):
        with patch.object(Path, "is_junction", return_value=True):
            with self.assertRaisesRegex(ValueError, "junctions"):
                with use_profile(self.root, "save-check", self.pin):
                    self.fail("Junction was allowed")

    def test_prelaunch_backup_preserves_original_save(self):
        with use_profile(self.root, "save-check", self.pin) as saves:
            (saves / "synthetic.sav").write_bytes(b"before launch")
            before = save_inventory(saves)
            destination = self.root / "local/evidence/fixture/save-before"
            backup_before_launch(saves, destination, before)
            (saves / "synthetic.sav").write_bytes(b"after launch")
            self.assertEqual((destination / "synthetic.sav").read_bytes(), b"before launch")
            self.assertEqual(save_inventory(destination), before)

    def test_capture_keeps_prior_evidence_immutable_across_profile_reuse(self):
        import baseline
        package = self.root / "package"
        package.mkdir()
        executable, image = package / "fixture.exe", package / "fixture_image.bin"
        executable.write_bytes(b"source-owned executable placeholder; never run")
        image.write_bytes(b"source-owned image placeholder")
        for name in ("package.json", "build-report.json"):
            (package / name).write_text("{}")
        pin_path = self.root / "input.json"
        pin_path.write_text(json.dumps(self.pin))
        launched = []

        def synthetic_process(command, *, env, stdout, **kwargs):
            saves = Path(env["SR_MEMSTICK"])
            launched.append(saves)
            (saves / "fixture.sav").write_bytes(f"fixture state {len(launched)}".encode())
            stdout.write("Synthetic process only; no game save semantics exercised.\n")
            if "SR_AUDIODUMP" in env:
                import wave
                with wave.open(env["SR_AUDIODUMP"], "wb") as audio:
                    audio.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
                    audio.writeframes(bytes(480 * 4))
            return SimpleNamespace(wait=lambda timeout: 0)

        command = [str(executable), "--image", str(image)]
        with patch.object(baseline.r, "ROOT", self.root), patch.object(baseline.r, "INPUT_PIN", pin_path), \
             patch.object(baseline.r, "launch_plan", return_value=(command, {}, package)) as launcher, \
             patch.object(baseline, "source_identity", return_value={"fixture": True}), \
             patch.object(baseline, "hardware", return_value={"fixture": True}), \
             patch.object(baseline.subprocess, "Popen", side_effect=synthetic_process):
            self.assertEqual(baseline.capture(self.root / "fixture.iso", "first-run", False, 20,
                                              "save-check", profile_graphics=True), 0)
            first = self.root / "local/evidence/first-run"
            index = json.loads((first / "artifacts.json").read_text())
            launcher.return_value = (command, {
                "SR_DATA_REWRITE_GUEST": "synthetic.arc",
                "SR_DATA_REWRITE_STOCK_SHA256": "a" * 64,
                "SR_DATA_REWRITE_FILE": str(self.root / "synthetic.arc"),
                "SR_DATA_REWRITE_SHA256": "b" * 64,
                "SR_PROFILE": "1",  # unowned inherited diagnostics must be removed
            }, package)
            self.assertEqual(baseline.capture(self.root / "fixture.iso", "second-run", False, 20, "save-check"), 0)
        self.assertEqual(launched[0], launched[1])
        first_record = json.loads((first / "run.json").read_text())
        self.assertEqual(first_record["settings"]["SR_GPU_TIMESTAMPS"], "1")
        self.assertEqual(first_record["settings"]["SR_GE_CAPTURE_PATH"], str(first / "busy-frame.ngef"))
        for name, expected in index.items():
            self.assertEqual(fingerprint(first / name), expected)
        second = self.root / "local/evidence/second-run"
        self.assertEqual((second / "save-before/fixture.sav").read_bytes(), b"fixture state 1")
        record = json.loads((second / "run.json").read_text())
        self.assertNotIn("SR_GPU_TIMESTAMPS", record["settings"])
        self.assertNotIn("SR_PROFILE", record["settings"])
        self.assertEqual(record["settings"]["SR_DATA_REWRITE_SHA256"], "b" * 64)
        self.assertEqual(record["narration_timing"]["mode"], "corrected")
        self.assertEqual(record["observed"]["narration_audio"]["sample_rate"], 48000)
        self.assertEqual(record["observed"]["narration_audio"]["duration_seconds"], 0.01)
        self.assertEqual(record["save_changes"]["modified"], ["fixture.sav"])
        self.assertEqual(record["protocol_status"], "INCONCLUSIVE")


if __name__ == "__main__":
    unittest.main()
