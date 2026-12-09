#!/usr/bin/env python3
"""Local verification using two closed, independently encoded AV1 GOPs."""
import json
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import segment_ivf as s


class Publication(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.group = self.root / 'input.complete'
        shutil.copytree(FIXTURE, self.group)
        self.out = self.root / 'output'

    def publish(self, reference=None):
        return s.assemble_and_publish(self.group, self.out, 2, 640, 384, reference)

    def absent(self):
        self.assertFalse(self.out.exists())
        self.assertFalse(list(self.root.glob('.output.staging-*')))

    def test_actual_dual_decode(self):
        r = self.publish()
        self.assertTrue(r['dual_decoder_exact'])
        self.assertEqual(r['frames'], 4)
        self.assertEqual(r, json.loads((self.out / 'receipt.json').read_text()))
        self.assertEqual({x.name for x in self.out.iterdir()}, {'ordered.ivf', 'ordered.yuv', 'receipt.json'})
        self.assertFalse(list(self.root.glob('.output.staging-*')))

    def test_wrong_reference(self):
        ref = self.root / 'ref.json'
        ref.write_text(json.dumps({'gops': 0}))
        with self.assertRaises(ValueError):
            self.publish(ref)
        self.absent()

    def test_truncated_packet(self):
        p = self.group / 'g1.ivf'
        p.write_bytes(p.read_bytes()[:-1])
        with self.assertRaises(ValueError):
            self.publish()
        self.absent()

    def test_real_decoder_mismatch(self):
        p = self.group / 'g1.yuv'
        b = bytearray(p.read_bytes())
        b[0] ^= 1
        p.write_bytes(b)
        with self.assertRaisesRegex(ValueError, 'reconstruction mismatch'):
            self.publish()
        self.absent()

    def test_existing_output(self):
        self.out.mkdir()
        with self.assertRaises(ValueError):
            self.publish()
        self.assertEqual(list(self.out.iterdir()), [])

    def test_competing_empty_output(self):
        original = s.publish_noreplace

        def compete(staged, destination):
            destination.mkdir()
            original(staged, destination)

        with patch.object(s, 'publish_noreplace', compete), self.assertRaises(FileExistsError):
            self.publish()
        self.assertEqual(list(self.out.iterdir()), [])
        self.assertFalse(list(self.root.glob('.output.staging-*')))


if __name__ == '__main__':
    import sys
    FIXTURE = Path(sys.argv.pop(1)).resolve()
    unittest.main()
