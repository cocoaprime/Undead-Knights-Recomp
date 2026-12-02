# SPDX-License-Identifier: GPL-3.0-or-later
"""Source-owned packed-resource, script-cadence and payload-identity checks."""

import copy
import hashlib
import json
from pathlib import Path
import random
import struct
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import narration_sync as n


class NarrationSyncTests(unittest.TestCase):
    def test_prefix_and_ring_round_trips_including_overlapping_matches(self):
        rng = random.Random(791)
        for data in (b"A", bytes(range(256)), bytes(5000), b"overlap" * 900,
                     bytes(rng.randrange(256) for _ in range(9000))):
            with self.subTest(length=len(data)):
                self.assertEqual(n.unpack_hlh(n.pack_hlh(data)), data)
                self.assertEqual(n.unpack_hlh(n.pack_hlh_literals(data)), data)

    def test_corrupt_resources_fail_instead_of_returning_partial_output(self):
        for bad in (b"", bytes(4), b"\x00\x40\x00\x00\x00",
                    b"\x00\x00\x00\x01\x00",
                    b"\x00\x00\x00\x02\x40\x00\x00"):
            with self.subTest(data=bad), self.assertRaises(ValueError):
                n.unpack_hlh(bad)
        for data in (b"", bytes(n.MAX_RESOURCE + 1)):
            with self.assertRaises(ValueError):
                n.pack_hlh(data)

    def test_only_real_constant_wait_calls_are_scaled(self):
        script = (b'-- System.Wait(99)\n--[=[System.Wait(99)]=]\n'
                  b'local s = "System.Wait(99)"\nlocal t = [=[System.Wait(99)]=]\n'
                  b'System.Wait(1)\nSystem . Wait ( -- note\n 10 )\n')
        result = n.rescale_waits(script, 2)
        self.assertIn(b'System.Wait(2)', result)
        self.assertIn(b'20 )', result)
        self.assertEqual(script.count(b'System.Wait(99)'), result.count(b'System.Wait(99)'))
        for unexpected in (b'System.Wait(amount)', b'System.Wait(0)', b'System.Wait(1.5)'):
            with self.subTest(script=unexpected), self.assertRaises(ValueError):
                n.rescale_waits(unexpected, 1)
        with self.assertRaises(ValueError):
            n.rescale_waits(b'System.Wait(1)', 2)

    @staticmethod
    def archive():
        script = b'-- synthetic narration\nSystem.Wait(1)\nSystem.Wait(10)\n'
        names = ['synthetic.lst', 'narration.hlh'] + [f'keep{i}.dat' for i in range(6)]
        listing = ('\r\n'.join(names) + '\r\n').encode('ascii')
        resources = [listing, n.pack_hlh(script)] + [bytes([i]) * 33 for i in range(6)]
        resources = [x + bytes((-len(x)) % 32 + (256 if i == 1 else 0))
                     for i, x in enumerate(resources)]
        offsets, at = [], 32
        for data in resources:
            offsets.append(at)
            at += len(data)
        data = struct.pack('<8I', *offsets) + b''.join(resources)
        contract = {'archive_sha256': hashlib.sha256(data).hexdigest(),
                    'member': 'narration.hlh', 'script_sha256': hashlib.sha256(script).hexdigest(),
                    'wait_calls': 2}
        return data, contract

    def test_archive_changes_one_resource_and_preserves_all_offsets_and_size(self):
        data, contract = self.archive()
        result, report = n.transform_archive(data, contract)
        self.assertEqual(len(result), len(data))
        self.assertEqual(result[:32], data[:32])
        before, after = n.archive_members(data), n.archive_members(result)
        self.assertEqual(before[:1] + before[2:], after[:1] + after[2:])
        self.assertEqual(n.unpack_hlh(after[1][1]),
                         n.rescale_waits(n.unpack_hlh(before[1][1]), 2))
        self.assertEqual(report['unchanged_members'], 7)

    def test_wrong_archive_script_or_layout_is_refused(self):
        data, contract = self.archive()
        for changes in ({'archive_sha256': '0' * 64}, {'script_sha256': '0' * 64},
                        {'member': 'missing.hlh'}, {'wait_calls': 1}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                n.transform_archive(data, dict(contract, **changes))
        for data in (bytes(32), struct.pack('<I', 0xffffffff),
                     struct.pack('<8I', *([32] * 8)) + bytes(32)):
            with self.assertRaises(ValueError):
                n.archive_members(data)

    def test_clean_launch_selection_checks_payload_input_and_transform_identity(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            folder = root / 'build/data/title-patches/ULUS10453'
            folder.mkdir(parents=True)
            payload = folder / 'narration-sync.arc'
            payload.write_bytes(b'synthetic local correction')
            pin = {'iso': {'size_bytes': 123, 'sha256': 'a' * 64}}
            manifest = {'format': 'undead-knights-narration-payload-v1', 'iso': pin['iso'],
                        'file': str(payload), 'guest_path': 'synthetic.arc', 'stock_sha256': 'b' * 64,
                        'sha256': hashlib.sha256(payload.read_bytes()).hexdigest(),
                        'size_bytes': payload.stat().st_size,
                        'transform_source_sha256': hashlib.sha256(Path(n.__file__).read_bytes()).hexdigest()}
            path = folder / 'narration-sync.json'
            path.write_text(json.dumps(manifest), encoding='utf-8')
            self.assertEqual(n.launch_environment(root, pin, 'original'), {})
            self.assertEqual(n.launch_environment(root, pin, 'corrected')['SR_DATA_REWRITE_SHA256'],
                             manifest['sha256'])
            for change in ({'iso': {}}, {'transform_source_sha256': '0' * 64},
                           {'file': str(root / 'elsewhere.arc')}, {'sha256': '0' * 64}):
                altered = copy.deepcopy(manifest)
                altered.update(change)
                path.write_text(json.dumps(altered), encoding='utf-8')
                with self.subTest(change=change), self.assertRaises(ValueError):
                    n.launch_environment(root, pin, 'corrected')


if __name__ == '__main__':
    unittest.main()
