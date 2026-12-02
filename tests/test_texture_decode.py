# SPDX-License-Identifier: GPL-3.0-or-later
"""Exercise Nakagawa's production texture sampler with synthetic VRAM only."""

import os
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import recomp


class TextureDecodeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.environment = os.environ.copy()
        os.environ.update(recomp.environment())
        cls.temporary = tempfile.TemporaryDirectory(dir=ROOT / "build/tmp", prefix="texture-test-")
        cls.folder = Path(cls.temporary.name)
        sys.path.insert(0, str(recomp.FRAMEWORK / "tools"))
        from nk_cli import _build_vram_decoder
        cls.decoder = _build_vram_decoder(cls.folder)

    @classmethod
    def tearDownClass(cls):
        cls.temporary.cleanup()
        os.environ.clear()
        os.environ.update(cls.environment)

    def decode(self, payload, fmt, width=4, stride=4):
        image = bytearray(2 * 1024 * 1024)
        image[:len(payload)] = payload
        source, output = self.folder / "synthetic.vram", self.folder / "decoded.rgba"
        source.write_bytes(image)
        subprocess.run([str(self.decoder), str(source), "0x04000000", str(width), "4",
                        str(stride), str(fmt), "0", "0", "0", "-", str(output)],
                       check=True, capture_output=True)
        raw = output.read_bytes()
        self.assertEqual(len(raw), width * 4 * 4)
        return [tuple(raw[i:i + 4]) for i in range(0, len(raw), 4)]

    @staticmethod
    def block(fmt, first, second, indices=0xE4):
        # PSP DXT: four index rows, two RGB565 endpoints, then optional alpha.
        color = bytes([indices] * 4) + struct.pack("<HH", first, second)
        if fmt == 9:
            return color + bytes([255] * 8)
        if fmt == 10:
            return color + bytes(6) + bytes([255, 0])
        return color

    def test_compressed_red_blue_and_interpolation(self):
        for fmt in (8, 9, 10):
            with self.subTest(format=fmt):
                px = self.decode(self.block(fmt, 0xF800, 0x001F), fmt)
                for row in range(4):
                    red, blue, mostly_red, mostly_blue = px[row * 4:row * 4 + 4]
                    self.assertGreaterEqual(red[0], 248)
                    self.assertEqual(red[1:], (0, 0, 255))
                    self.assertGreaterEqual(blue[2], 248)
                    self.assertEqual((blue[0], blue[1], blue[3]), (0, 0, 255))
                    self.assertGreater(mostly_red[0], mostly_red[2])
                    self.assertGreater(mostly_blue[2], mostly_blue[0])

    def test_compressed_second_endpoint_and_green(self):
        for fmt in (8, 9, 10):
            with self.subTest(format=fmt):
                px = self.decode(self.block(fmt, 0x07E0, 0xF800, 0x44), fmt)
                self.assertEqual(px[0][0], 0)
                self.assertGreaterEqual(px[0][1], 252)
                self.assertGreaterEqual(px[1][0], 248)
                self.assertEqual(px[1][2], 0)

    def test_dxt1_punch_through(self):
        px = self.decode(self.block(8, 0x001F, 0xF800, 0xFF), 8)
        self.assertEqual(px, [(0, 0, 0, 0)] * 16)

    def test_dxt3_and_dxt5_alpha(self):
        color = self.block(8, 0xF800, 0x001F, 0)
        px3 = self.decode(color + struct.pack("<4H", *([0x8420] * 4)), 9)
        self.assertEqual([p[3] for p in px3[:4]], [0, 34, 68, 136])
        # Indices 0, 1, 6, 7 exercise both endpoints and transparent/opaque sentinels.
        bits = sum(c << (3 * i) for i, c in enumerate([0, 1, 6, 7] * 4))
        px5 = self.decode(color + bits.to_bytes(6, "little") + bytes([32, 200]), 10)
        self.assertEqual([p[3] for p in px5[:4]], [32, 200, 0, 255])

    def test_uncompressed_psp_formats_keep_red_in_low_bits(self):
        for fmt, red, blue in ((0, 0x001F, 0xF800), (1, 0x801F, 0xFC00),
                               (2, 0xF00F, 0xFF00), (3, 0xFF0000FF, 0xFFFF0000)):
            with self.subTest(format=fmt):
                word = "<I" if fmt == 3 else "<H"
                row = b"".join(struct.pack(word, p) for p in [red, blue] * 4)
                px = self.decode(row * 4, fmt, width=8, stride=8)
                self.assertGreaterEqual(px[0][0], 248)
                self.assertEqual(px[0][2], 0)
                self.assertGreaterEqual(px[1][2], 248)
                self.assertEqual(px[1][0], 0)


if __name__ == "__main__":
    unittest.main()
