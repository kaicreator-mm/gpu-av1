import unittest
from gop_audit import audit_frames

class TestGop(unittest.TestCase):
    def test_fixed_gop(self):
        rows = [{"key_frame": int(i % 4 == 0), "best_effort_timestamp": i*2} for i in range(10)]
        opts = dict(frames=10, fps=30, gop=4, time_base="1/60")
        self.assertEqual(audit_frames(rows, **opts)["keyframe_indices"], [0,4,8])
        for idx, patch in [(0, {"key_frame":0}), (4, {"key_frame":0}), (5, {"key_frame":1}),
                           (9, {"best_effort_timestamp":17}), (1, {"key_frame":2})]:
            bad = [dict(r) for r in rows]
            bad[idx].update(patch)
            with self.assertRaises(ValueError):
                audit_frames(bad, **opts)
        with self.assertRaises(ValueError):
            audit_frames(rows[:-1], **opts)
