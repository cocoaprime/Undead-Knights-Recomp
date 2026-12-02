# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic probe safety tests; no retail data or timing acceptance claims."""

import copy
import hashlib
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from native_timing import inspect_psmf_timing, summarize_probe, validate_probe


def _synthetic_sps(tick=1001, scale=48000, *, profile=77, vui=True,
                   progressive=True, timing=True):
    """Source-owned 32x16 AVC metadata, unrelated to any retail stream."""
    def ue(value):
        value = f"{value + 1:b}"
        return "0" * (len(value) - 1) + value
    header = f"{profile:08b}" + "00000000" + "00011110"
    header += ue(0) + ue(0) + ue(0) + ue(0) + ue(1) + "0" + ue(1) + ue(0)
    header += str(int(progressive))
    if not progressive:
        header += "0"
    header += "10" + str(int(vui))
    if vui:
        header += "0000" + str(int(timing))
        if timing:
            header += f"{tick:032b}{scale:032b}1"
    header += "1"  # rbsp_stop_one_bit
    header += "0" * (-len(header) % 8)
    rbsp = bytes(int(header[i:i + 8], 2) for i in range(0, len(header), 8))
    escaped = bytearray()
    zeros = 0
    for byte in rbsp:
        if zeros == 2 and byte <= 3:
            escaped.append(3)
            zeros = 0
        escaped.append(byte)
        zeros = zeros + 1 if byte == 0 else 0
    return b"\x00\x00\x01\x67" + escaped


def _video_pes(payload):
    return b"\x00\x00\x01\xe0" + (len(payload) + 3).to_bytes(2, "big") + b"\x80\x00\x00" + payload


class MediaTimingTests(unittest.TestCase):
    def test_declared_fraction_is_preserved_without_video_clock_mutation(self):
        stream = b"PSMF" + _video_pes(_synthetic_sps())
        result = inspect_psmf_timing(stream)
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["timing"][0]["nominal_frame_rate"],
                         {"numerator": 24000, "denominator": 1001})
        self.assertTrue(result["timing"][0]["fixed_frame_rate"])
        self.assertIn("no live frame-rate", result["scope"])

    def test_split_nal_across_pes_and_repeated_parameter_sets(self):
        nal = _synthetic_sps()
        result = inspect_psmf_timing(b"PSMF" + _video_pes(nal[:9]) +
                                    _video_pes(nal[9:] + nal))
        self.assertEqual(result["status"], "OBSERVED")
        self.assertEqual(result["sps_count"], 2)
        self.assertEqual(len(result["timing"]), 1)

    def test_missing_declarations_never_default_to_thirty_or_sixty(self):
        for payload in (b"\x00\x00\x01\x09\xf0", _synthetic_sps(vui=False),
                        _synthetic_sps(timing=False)):
            result = inspect_psmf_timing(b"PSMF" + _video_pes(payload))
            self.assertEqual(result["status"], "NOT_OBSERVED")
            self.assertFalse(any("nominal_frame_rate" in x for x in result["timing"]))

    def test_conflicting_clocks_are_mixed_not_silently_selected(self):
        result = inspect_psmf_timing(b"PSMF" + _video_pes(_synthetic_sps() +
                                    _synthetic_sps(tick=1, scale=120)))
        self.assertEqual(result["status"], "MIXED")
        self.assertEqual(len(result["timing"]), 2)

    def test_unsupported_profiles_and_fields_do_not_infer_rate(self):
        for nal in (_synthetic_sps(profile=100), _synthetic_sps(progressive=False)):
            result = inspect_psmf_timing(b"PSMF" + _video_pes(nal))
            self.assertEqual(result["status"], "UNSUPPORTED")
            self.assertNotIn("nominal_frame_rate", result["timing"][0])

    def test_zero_clock_truncated_sps_and_oversized_codes_are_invalid(self):
        for nal in (_synthetic_sps(tick=0), _synthetic_sps(scale=0),
                    b"\x00\x00\x01\x67\x4d", b"\x00\x00\x01\x67\x4d\x00\x1e" + bytes(8)):
            self.assertEqual(inspect_psmf_timing(b"PSMF" + _video_pes(nal))["status"], "INVALID")

    def test_partial_last_pes_is_explicit_and_malformed_packet_refused(self):
        stream = b"PSMF" + _video_pes(_synthetic_sps())
        self.assertEqual(inspect_psmf_timing(stream[:-2])["status"], "NOT_OBSERVED")
        self.assertTrue(inspect_psmf_timing(stream[:-2])["incomplete_final_pes"])
        for bad in (b"not a PSMF", b"PSMF\x00\x00\x01\xe0\x00\x00\x80\x00\x00",
                    b"PSMF\x00\x00\x01\xe0\x00\x03\x80\x00\x09"):
            with self.assertRaises(ValueError):
                inspect_psmf_timing(bad)


class NativeTimingTests(unittest.TestCase):
    def setUp(self):
        self.base = 0x1000
        self.elf = b"synthetic ELF identity placeholder"
        self.image = struct.pack("<8I", 1, 2, 3, 4, 5, 6, 7, 8)
        self.config = {
            "format": "undead-knights-clock-probe-v1", "image_base": self.base,
            "elf_sha256": hashlib.sha256(self.elf).hexdigest(),
            "image_sha256": hashlib.sha256(self.image).hexdigest(),
            "signatures": [{"pc": self.base, "word": 1}],
            "watch_address": self.base + 4, "watch_bytes": 28,
        }

    def test_exact_bindings_pass_without_mutation(self):
        before = copy.deepcopy(self.config)
        self.assertEqual(validate_probe(self.config, self.elf, self.image, self.base), before)
        self.assertEqual(self.config, before)

    def test_other_input_image_or_base_refused(self):
        for elf, image, base in ((b"other", self.image, self.base),
                                 (self.elf, bytes(32), self.base),
                                 (self.elf, self.image, self.base + 4)):
            with self.subTest(base=base), self.assertRaises(ValueError):
                validate_probe(self.config, elf, image, base)

    def test_wrong_signature_and_unaligned_or_outside_sites_refused(self):
        for signature in ({"pc": self.base, "word": 9},
                          {"pc": self.base + 1, "word": 1},
                          {"pc": self.base - 4, "word": 1},
                          {"pc": self.base + 32, "word": 1},
                          {"pc": self.base, "word": True}):
            config = dict(self.config, signatures=[signature])
            with self.subTest(signature=signature), self.assertRaises(ValueError):
                validate_probe(config, self.elf, self.image, self.base)

    def test_watch_bounds_and_missing_signatures_refused(self):
        for fields in ({"watch_bytes": 0}, {"watch_bytes": 129}, {"watch_bytes": 32},
                       {"watch_address": self.base - 4}, {"watch_address": self.base + 1},
                       {"watch_bytes": True}, {"signatures": []}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                validate_probe(dict(self.config, **fields), self.elf, self.image, self.base)

    def test_context_requires_verified_pc_and_bounded_registers(self):
        good = {"pc": self.base, "register": 4, "words": 32}
        validate_probe(dict(self.config, store_context=good), self.elf, self.image, self.base)
        for fields in ({"pc": self.base + 4}, {"register": 32}, {"register": -1},
                       {"words": 33}, {"words": 0}):
            with self.subTest(fields=fields), self.assertRaises(ValueError):
                validate_probe(dict(self.config, store_context=dict(good, **fields)),
                               self.elf, self.image, self.base)

    def test_missing_audio_and_clock_data_never_count_as_observed(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "runtime.log").write_text("normal startup\n", encoding="utf-8")
            result = summarize_probe(folder)
            self.assertEqual(result["status"], "NOT_OBSERVED")
            self.assertEqual(result["audio"]["status"], "NOT_OBSERVED")

    def test_pcm_duration_uses_device_sample_rate(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            (folder / "runtime.log").write_text("SR_WATCH: pc=0x1000\n", encoding="utf-8")
            with wave.open(str(folder / "audio.wav"), "wb") as stream:
                stream.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
                stream.writeframes(bytes(48000 * 2 * 2))
            result = summarize_probe(folder)
            self.assertEqual(result["audio"]["duration_seconds"], 1.0)
            self.assertEqual(result["audio"]["sample_rate"], 48000)
            self.assertIn("no simulation", result["acceptance"])


if __name__ == "__main__":
    unittest.main()
