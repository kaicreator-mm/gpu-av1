import tempfile
import unittest
from pathlib import Path
from scaling_probe import EXTS, pair_hashes, plan, receipt, verify_group, quiet, swap_observation, regression_status


class Scaling(unittest.TestCase):
    def test_bounded_plan(self):
        scale = plan('scale', 4)
        self.assertEqual([x[0] for x in scale], [4, 8, 15, 16])
        self.assertEqual([x[-1] for x in scale], [0, 0, 1, 1])
        for n in (4, 8, 15, 16):
            arms = plan('tune', n)
            self.assertEqual(len(arms), 6)
            self.assertEqual(len(set(arms)), 6)
            self.assertTrue(all(x[0] == n and sum(a != b for a, b in zip(x, arms[0])) <= 1 for x in arms))
        with self.assertRaises(RuntimeError):
            plan('tune', 3)

    def test_receipt(self):
        log = ('GROUP 8 1 8 2000000000\nGROUP_RECEIPT 32 32 8 0\n'
               'GROUP_TUNING 32 8 8 1 0 100 2 8 0 8 16\n'
               'EVENT_FUSED_RECEIPT 8192 4000 3000 2 8 720000 10000 6000000 8192 0\n'
               'EVENT_TIMING_RECEIPT 400000 800000 1200000 1600000 20000 5000 1000 8 1000 1000 2000 4000\n')
        cfg = plan('scale', 4)[1]
        self.assertEqual(receipt(log, cfg, 32)['fps'], 32)
        self.assertEqual(receipt(log, cfg, 32)['slot_wait_ns_per_group'], 200)
        self.assertEqual(receipt(log, cfg, 32)['proof_wait_ns_per_group'], 400)
        for bad in (log.replace('1000 1000 2000 4000', '1000 1000 2001 4000'),
                    log.replace('5000 1000 8', '5001 1000 8'),
                    log.replace('20000 5000', '2000000 5000'),
                    log.replace('5000 1000 8', '5000 1000 9')):
            with self.assertRaises(RuntimeError):
                receipt(bad, cfg, 32)
        for bad in (log.replace('32 32 8 0', '32 31 8 0'), log.replace('100 2 8 0 8 16', '250 2 8 0 8 16'),
                    log.replace('8192 0\n', '8191 1\n'), log.replace('3000 2 8', '3000 3 8'), log + log):
            with self.assertRaises(RuntimeError):
                receipt(bad, cfg, 32)

    def test_hashes(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / 'a.complete'; p.mkdir()
            for i in range(16):
                for e in EXTS:
                    (p / (f'g{i}-{e}' if e.startswith('key.') else f'g{i}.{e}')).write_bytes(e.encode())
            ref = pair_hashes(p, 0)
            verify_group(p, 16, ref)
            (p / 'g15.yuv').write_bytes(b'bad')
            with self.assertRaisesRegex(RuntimeError, 'GOP 15'):
                verify_group(p, 16, ref)
            (p / 'g15.yuv').unlink()
            with self.assertRaisesRegex(RuntimeError, 'group extent'):
                verify_group(p, 16, ref)

    def test_swap_diagnostic(self):
        a, b = dict(swap=[10, 20]), dict(swap=[12, 20])
        self.assertEqual(swap_observation(a, b, True), [2, 0])
        for end in (b, dict(swap=[12, 21]), dict(swap=[9, 20])):
            with self.assertRaises(RuntimeError):
                swap_observation(a, end, end is not b)
        log = '1/2 Test #1: a ...***Failed 0.1 sec\nswap quiet\n\n    Start 2: b\n2/2 Test #2: b ... Passed\n\n50% tests passed, 1 tests failed out of 2\n'
        self.assertEqual(regression_status(8, log, True), 'HOLD_SWAP_IN_DIAGNOSTIC_ONLY')
        self.assertEqual(regression_status(0, '', False), 'PASS')
        seen = []
        dma = log.replace('Test #1: a ', 'Test #1: hetero_device_rolling_host ').replace('swap quiet', 'actual DMA counts')
        self.assertEqual(regression_status(8, dma, True, seen.append), 'HOLD_SWAP_IN_DIAGNOSTIC_ONLY')
        self.assertEqual(seen, ['hetero_device_rolling_host'])
        for rc, text, allow in ((8, log, False), (8, log.replace('swap quiet', 'actual DMA counts'), True), (1, log, True)):
            with self.assertRaises(RuntimeError):
                regression_status(rc, text, allow)

    def test_pressure(self):
        quiet(dict(available=14 * 1024**3, cpu_psi10=0))
        for s in (dict(available=12 * 1024**3, cpu_psi10=0), dict(available=60 * 1024**3, cpu_psi10=11)):
            with self.assertRaises(RuntimeError):
                quiet(s)


if __name__ == '__main__':
    unittest.main()
