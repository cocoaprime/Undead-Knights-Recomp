# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic installer failure/recovery tests. No retail game data is required."""
import hashlib
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
import uuid
import zipfile

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import setup_backend as s


class SetupTests(unittest.TestCase):
    def setUp(self):
        (ROOT / "build/tmp").mkdir(parents=True, exist_ok=True)
        self.temporary = tempfile.TemporaryDirectory(dir=ROOT / "build/tmp")
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.destination = self.root / "App with spaces"
        self.state = self.root / "state"
        self.state.mkdir()
        self.iso = self.root / "original.iso"
        self.iso.write_bytes(b"synthetic disc, not retail")
        self.token = uuid.uuid4().hex

    def app(self, path, content=b"old", extra=False):
        path.mkdir(exist_ok=True)
        (path / "game.exe").write_bytes(content)
        s.atomic_json(path / s.MARKER, {"app_id": s.APP_ID, "owned_files": ["game.exe"],
                                       "install_root": str(self.destination), "state_root": str(self.state)})
        if extra:
            (path / "user-note.txt").write_text("keep me")

    def stage(self):
        stage, previous = s.transaction_paths(self.destination, self.token)
        self.app(stage, b"new")
        s.atomic_json(stage / ".setup-owner.json", {"token": self.token})
        marker = s.read_json(stage / s.MARKER)
        marker["owned_files"].append(".setup-owner.json")
        s.atomic_json(stage / s.MARKER, marker)
        return stage, previous

    def test_destination_rejects_original_workspace_state_and_unrelated_files(self):
        worker = self.root / "worker"
        for destination in (self.root, self.iso, worker, worker / "child", self.state):
            with self.subTest(destination=destination), self.assertRaises(ValueError):
                s.validate_destination(destination, worker, self.state, self.iso)
        unknown = self.root / "unrelated"
        unknown.mkdir()
        (unknown / "keep").write_bytes(b"user")
        with self.assertRaises(ValueError):
            s.validate_destination(unknown, worker, self.state, self.iso)
        self.assertEqual((unknown / "keep").read_bytes(), b"user")

    def test_promotion_retains_saves_and_unknown_files(self):
        self.app(self.destination, extra=True)
        (self.state / "save").write_bytes(b"progress")
        stage, previous = self.stage()
        s.promote(stage, self.destination, self.state, self.token)
        self.assertEqual((self.destination / "game.exe").read_bytes(), b"new")
        self.assertEqual((self.state / "save").read_bytes(), b"progress")
        self.assertEqual((previous / "user-note.txt").read_text(), "keep me")
        self.assertFalse((previous / "game.exe").exists())
        self.assertFalse(s.journal_path(self.state, self.destination).exists())

    def test_locked_promotion_restores_previous_and_retry_cleans_stage(self):
        self.app(self.destination)
        stage, previous = self.stage()
        replace = s.os.replace
        def fail_new(source, target):
            if Path(source) == stage and Path(target) == self.destination:
                raise PermissionError("synthetic locked destination")
            return replace(source, target)
        with patch.object(s.os, "replace", side_effect=fail_new), self.assertRaises(PermissionError):
            s.promote(stage, self.destination, self.state, self.token)
        self.assertEqual((self.destination / "game.exe").read_bytes(), b"old")
        s.recover(self.destination, self.state)
        self.assertFalse(stage.exists())
        self.assertFalse(previous.exists())
        self.assertEqual((self.destination / "game.exe").read_bytes(), b"old")

    def test_interrupted_rename_recovers_previous_install(self):
        self.app(self.destination)
        stage, previous = self.stage()
        s.atomic_json(s.journal_path(self.state, self.destination),
                      {"destination": str(self.destination), "token": self.token, "phase": "ready"})
        s.os.replace(self.destination, previous)
        s.recover(self.destination, self.state)
        self.assertEqual((self.destination / "game.exe").read_bytes(), b"old")
        self.assertFalse(stage.exists())

    def test_interrupted_staging_does_not_replace_working_game(self):
        self.app(self.destination)
        stage, _ = self.stage()
        s.atomic_json(s.journal_path(self.state, self.destination),
                      {"destination": str(self.destination), "token": self.token, "phase": "staging"})
        s.recover(self.destination, self.state)
        self.assertEqual((self.destination / "game.exe").read_bytes(), b"old")
        self.assertFalse(stage.exists())

    def test_forged_cleanup_token_or_path_refused(self):
        stage, _ = self.stage()
        with self.assertRaises(ValueError):
            s.remove_temporary(stage, self.destination, uuid.uuid4().hex)
        with self.assertRaises(ValueError):
            s.remove_temporary(self.root, self.destination, self.token)
        self.assertTrue((stage / "game.exe").exists())

    def test_uninstall_validates_entire_owned_plan_before_deleting(self):
        self.app(self.destination)
        marker = s.read_json(self.destination / s.MARKER)
        marker["owned_files"].append("../original.iso")
        s.atomic_json(self.destination / s.MARKER, marker)
        with self.assertRaises(ValueError):
            s.remove_owned_install(self.destination)
        self.assertEqual((self.destination / "game.exe").read_bytes(), b"old")
        self.assertTrue(self.iso.exists())

    def test_default_uninstall_preserves_iso_state_and_unknown_file(self):
        self.app(self.destination, extra=True)
        (self.state / "save").write_bytes(b"progress")
        s.uninstall(self.destination, self.state)
        self.assertFalse((self.destination / "game.exe").exists())
        self.assertTrue(self.iso.exists())
        self.assertEqual((self.state / "save").read_bytes(), b"progress")
        self.assertTrue((self.destination / "user-note.txt").exists())

    def test_owned_link_is_refused_before_any_uninstall_deletion(self):
        self.app(self.destination)
        target = self.destination / "game.exe"
        with patch.object(Path, "is_junction", lambda path: path == target):
            with self.assertRaisesRegex(ValueError, "links or junctions"):
                s.remove_owned_install(self.destination)
        self.assertEqual(target.read_bytes(), b"old")

    def test_settings_write_refuses_linked_destination(self):
        target = self.state / "settings.json"
        with patch.object(Path, "is_junction", lambda path: path == target):
            with self.assertRaisesRegex(ValueError, "links or junctions"):
                s.atomic_json(target, {"unsafe": "write"})
        self.assertFalse(target.exists())

    def test_wrong_iso_prevents_compile_and_changes_nothing(self):
        self.app(self.destination)
        worker = self.root / "worker"
        worker.mkdir()
        s.atomic_json(worker / "installer-contract.json", {"input_pin": {"iso": {"size_bytes": 1, "sha256": "0" * 64}}})
        with patch.object(s, "ROOT", worker), patch.object(s, "compile_game") as compile_game:
            with self.assertRaises(ValueError):
                s.install(self.iso, self.destination, self.state, self.root / "downloads", False)
            compile_game.assert_not_called()
        self.assertEqual((self.destination / "game.exe").read_bytes(), b"old")

    def test_failed_compile_keeps_prior_game_and_nondefault_settings(self):
        self.app(self.destination)
        worker = self.root / "worker"
        worker.mkdir()
        s.atomic_json(self.state / "settings.json", {"custom": "retain"})
        s.atomic_json(worker / "installer-contract.json", {"input_pin": {"iso": {"size_bytes": self.iso.stat().st_size, "sha256": s.digest(self.iso)}}, "channel": {"minimum_free_bytes": 0}})
        with patch.object(s, "ROOT", worker), patch.object(s, "compile_game", side_effect=ValueError("canceled build")):
            with self.assertRaisesRegex(ValueError, "canceled"):
                s.install(self.iso, self.destination, self.state, self.root / "downloads", False)
        self.assertEqual((self.destination / "game.exe").read_bytes(), b"old")
        self.assertEqual(s.read_json(self.state / "settings.json"), {"custom": "retain"})

    def test_cooperative_cancel_after_compile_keeps_existing_game(self):
        self.app(self.destination)
        worker = self.root / "worker"
        worker.mkdir()
        cancel = self.state / "cancel"
        s.atomic_json(self.state / "settings.json", {"custom": "retain"})
        s.atomic_json(worker / "installer-contract.json", {"input_pin": {"iso": {"size_bytes": self.iso.stat().st_size, "sha256": s.digest(self.iso)}}, "channel": {"minimum_free_bytes": 0}})
        def complete_step(*args):
            cancel.write_text("cancel")
        with patch.object(s, "ROOT", worker), patch.object(s, "compile_game", side_effect=complete_step), patch.object(s, "stage_application") as stage:
            with self.assertRaisesRegex(ValueError, "canceled before staging"):
                s.install(self.iso, self.destination, self.state, self.root / "downloads", False, cancel)
            stage.assert_not_called()
        self.assertEqual((self.destination / "game.exe").read_bytes(), b"old")
        self.assertEqual(s.read_json(self.state / "settings.json"), {"custom": "retain"})

    def test_build_and_game_lock_conflicts_are_reported(self):
        with s.exclusive(self.state / "game.lock"):
            with self.assertRaisesRegex(ValueError, "Close the game"):
                with s.exclusive(self.state / "game.lock"):
                    self.fail("second writer admitted")

    def test_extracted_asset_verification_needs_no_iso_and_rejects_corruption(self):
        import recomp as r
        from input_identity import fingerprint
        data = self.root / "data"
        assets = data / "disc-assets"
        assets.mkdir(parents=True)
        item = assets / "sound.dat"
        item.write_bytes(b"synthetic audio")
        module = data / "titles/ULUS10453/decrypted/EBOOT.elf"
        module.parent.mkdir(parents=True)
        module.write_bytes(b"synthetic code")
        pin = {"iso": {"sha256": "0" * 64, "size_bytes": 1},
               "plain_files": {"EBOOT.elf": fingerprint(module)}}
        record = {"format": "undead-knights-assets-v1", "iso": pin["iso"],
                  "files": {"sound.dat": fingerprint(item)}}
        s.atomic_json(data / "disc-assets.json", record)
        self.iso.unlink()
        with patch.object(r, "DATA", data):
            r.verify_installed_assets(pin)
            item.write_bytes(b"damaged audio!!")
            with self.assertRaises(ValueError):
                r.verify_installed_assets(pin)
            item.unlink()
            with self.assertRaisesRegex(ValueError, "rerun setup"):
                r.verify_installed_assets(pin)
            record["files"] = {"../original.iso": {"sha256": "0" * 64}}
            s.atomic_json(data / "disc-assets.json", record)
            with self.assertRaises(ValueError):
                r.verify_installed_assets(pin)

    def test_low_space_refuses_build_without_replacing_previous(self):
        self.app(self.destination)
        worker = self.root / "worker"
        worker.mkdir()
        s.atomic_json(worker / "installer-contract.json", {"input_pin": {"iso": {"size_bytes": self.iso.stat().st_size, "sha256": s.digest(self.iso)}}, "channel": {"minimum_free_bytes": 100}})
        from collections import namedtuple
        usage = namedtuple("Usage", "total used free")
        with patch.object(s, "ROOT", worker), patch.object(s.shutil, "disk_usage", return_value=usage(100, 100, 0)), patch.object(s, "compile_game") as compile_game:
            with self.assertRaisesRegex(ValueError, "free space"):
                s.install(self.iso, self.destination, self.state, self.root / "downloads", False)
            compile_game.assert_not_called()
        self.assertEqual((self.destination / "game.exe").read_bytes(), b"old")

    def test_framework_archive_hash_and_path_escape_refused(self):
        archive = self.root / "source.zip"
        revision = "a" * 40
        with zipfile.ZipFile(archive, "w") as output:
            output.writestr("Nakagawa-Recomp-" + revision + "/../../outside", "bad")
        with self.assertRaisesRegex(ValueError, "hash mismatch"):
            s.extract_framework(archive, self.root / "untouched", revision, "0" * 64)
        self.assertFalse((self.root / "untouched").exists())
        with self.assertRaisesRegex(ValueError, "path escape"):
            s.extract_framework(archive, self.root / "extracted", revision, s.digest(archive))
        self.assertFalse((self.root / "outside").exists())


if __name__ == "__main__":
    unittest.main()
