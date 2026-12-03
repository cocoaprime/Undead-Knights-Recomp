# SPDX-License-Identifier: GPL-3.0-or-later
"""Compile production Nakagawa input helpers against synthetic host states.

CAM-06/07 supporting preflight, not game-owned camera/aim-state verification.
Link-time optimization discards unused disk/platform code; no stub replaces it.
"""
from pathlib import Path
import copy
import hashlib
import shutil
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import recomp
from controller_input import direct_controller_calls, validate_probe


class ControllerCensusTests(unittest.TestCase):
    def test_state_probe_identity_signatures_and_context_are_bounded(self):
        image, elf = bytes(16), b"synthetic executable"
        config = {"format": "undead-knights-controller-probe-v1",
                  "elf_sha256": hashlib.sha256(elf).hexdigest(),
                  "image_sha256": hashlib.sha256(image).hexdigest(), "image_base": 0x1000,
                  "signatures": [{"pc": 0x1000, "word": 0}],
                  "store_context": {"pc": 0x1000, "register": 4, "offset": -560, "words": 6}}
        self.assertEqual(validate_probe(config, elf, image, 0x1000), config)
        for field, value in (("pc",0x1004), ("register",32), ("register",True),
                             ("offset",-65540), ("offset",1), ("words",0), ("words",33)):
            bad = copy.deepcopy(config); bad["store_context"][field] = value
            with self.subTest(field=field, value=value), self.assertRaises(ValueError):
                validate_probe(bad, elf, image, 0x1000)
        for bad_elf,bad_image,bad_base in ((b"changed",image,0x1000),(elf,bytes([1])+image[1:],0x1000),(elf,image,0x2000)):
            with self.assertRaises(ValueError):validate_probe(config,bad_elf,bad_image,bad_base)
        for field,value in (("signatures",[]),("signatures",[None]),("store_context",None)):
            bad=copy.deepcopy(config);bad[field]=value
            with self.assertRaises(ValueError):validate_probe(bad,elf,image,0x1000)

    def test_calls_and_tail_jumps_only_in_executable_ranges(self):
        base, stub, nid = 0x1000, 0x1080, 123
        image = struct.pack("<IIII", (3 << 26) | (stub >> 2),
                            (2 << 26) | (stub >> 2), 0, (3 << 26) | (stub >> 2))
        report = direct_controller_calls(image, base, [(base, base + 12)], {stub: ("sceCtrl", nid)}, {nid: "syntheticCtrl"})
        self.assertEqual([call["transfer"] for call in report["calls"]], ["call", "tail-jump"])
        self.assertEqual([call["pc"] for call in report["calls"]], [base, base + 4])
        for call in report["calls"]:
            self.assertEqual(call["target"], stub)
            self.assertEqual(call["import"]["name"], "syntheticCtrl")
            self.assertEqual([row["pc"] for row in call["context"]], [base, base + 4, base + 8])

    def test_jump_region_uses_pc_plus_four(self):
        base, stub = 0x0FFFFFFC, 0x10000040
        image = struct.pack("<I", (3 << 26) | ((stub >> 2) & 0x03FFFFFF))
        report = direct_controller_calls(image, base, [(base, base + 4)], {stub: ("sceCtrl", 1)}, {})
        self.assertEqual(report["calls"][0]["target"], stub)
        self.assertEqual(report["calls"][0]["import"]["name"], "unknown")

    def test_other_imports_and_indirect_calls_are_not_misclassified(self):
        image = struct.pack("<II", (3 << 26) | (0x1080 >> 2), 0x0320F809)
        report = direct_controller_calls(image, 0x1000, [(0x1000, 0x1008)],
                                         {0x1080: ("otherLibrary", 1), 0x1090: ("sceCtrl", 2)}, {})
        self.assertEqual(report["calls"], [])
        self.assertEqual(len(report["imports"]), 1)

    def test_invalid_or_overlapping_code_spans_refused(self):
        for spans in ([(0x1001, 0x1008)], [(0x1000, 0x100C)], [(0x1000, 0x1008), (0x1004, 0x1008)]):
            with self.subTest(spans=spans), self.assertRaises(ValueError):
                direct_controller_calls(bytes(8), 0x1000, spans, {}, {})
        with self.assertRaises(ValueError):
            direct_controller_calls(bytes(8), 0xFFFFFFFC, [], {}, {})


class ControllerInputTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        recomp.require_framework()
        environment = recomp.environment()
        compiler = shutil.which("gcc", path=environment["PATH"])
        if compiler is None:
            raise RuntimeError("Native input tests require the pinned GCC prerequisites")
        temporary_root = ROOT / "build/tmp"
        temporary_root.mkdir(parents=True, exist_ok=True)
        temporary = tempfile.TemporaryDirectory(dir=temporary_root, prefix="controller-test-")
        cls.addClassCleanup(temporary.cleanup)
        cls.executable = Path(temporary.name) / "controller-input.exe"
        source = recomp.FRAMEWORK / "src/core"
        build = subprocess.run([compiler, "-std=c11", "-O2", "-flto", "-Wall", "-Wextra", "-Werror",
                                "-ffunction-sections", "-fdata-sections", "-Wl,--gc-sections",
                                "-I", str(source), "-I", str(ROOT / "runtime"),
                                str(ROOT / "tests/controller_input.c"), str(ROOT / "runtime/camera_controls.c"),
                                str(ROOT / "runtime/camera_bridge.c"),
                                str(ROOT / "runtime/camera_guidance.c"),
                                str(ROOT / "runtime/hybrid_aim.c"),
                                str(source / "nk_input_profile.c"), "-lm", "-o", str(cls.executable)],
                               env=environment, capture_output=True, text=True, timeout=60)
        if build.returncode:
            raise RuntimeError("Production input harness failed to compile:\n" + build.stdout + build.stderr)
        cls.environment = environment

    def check_case(self, name):
        result = subprocess.run([str(self.executable), name], env=self.environment,
                                capture_output=True, text=True, timeout=10)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertIn("PASS " + name + ":", result.stdout)

    def test_proportional_shared_analog_and_remapping(self):
        self.check_case("analog")

    def test_logical_l_uses_profile_not_a_physical_button(self):
        self.check_case("logical-l")

    def test_logical_r_uses_profile_not_a_physical_button(self):
        self.check_case("logical-r")

    def test_original_dpad_with_both_sticks(self):
        self.check_case("dpad")

    def test_existing_keyboard_and_mouse_axis_precedence(self):
        self.check_case("arbitration")

    def test_claimed_and_post_interface_input_release(self):
        self.check_case("interface-gate")

    def test_camera_response_and_original_input_authority(self):
        self.check_case("camera-response")

    def test_aim_requires_explicit_context_and_whole_pair_priority(self):
        self.check_case("aim-routing")

    def test_r_guidance_keeps_l_distinct_and_preserves_neutral_fallback(self):
        self.check_case("camera-shoulders")

    def test_role_and_input_ownership_transitions(self):
        self.check_case("camera-transitions")

    def test_camera_integral_across_update_schedules(self):
        self.check_case("camera-cadence")

    def test_invalid_settings_and_calibrated_neutral(self):
        self.check_case("camera-config")

    def test_remapped_logical_r_and_original_axis_ownership(self):
        self.check_case("camera-remap")

    def test_router_consumes_original_post_interface_gate_actions(self):
        self.check_case("camera-gate")

    def test_scoped_camera_bridge_digital_authority_and_capture_rearm(self):
        self.check_case("camera-bridge")

    def test_guidance_scope_lifetime_and_stale_capture_tokens(self):
        self.check_case("guidance-scopes")

    def test_guidance_normalized_pair_and_unchanged_original_result(self):
        self.check_case("guidance-routing")

    def test_guidance_deflected_entry_and_capture_rearm(self):
        self.check_case("guidance-capture")

    def test_hybrid_prototype_free_xy_and_capture_rearm(self):
        self.check_case("hybrid-free")

    def test_hybrid_prototype_snap_eligibility_and_target_loss(self):
        self.check_case("hybrid-snap")

    def test_hybrid_prototype_cadence_and_stall_behavior(self):
        self.check_case("hybrid-cadence")


if __name__ == "__main__":
    unittest.main()
