import unittest
from device_timing import score_timing,summarize_score,KEYS
class Timing(unittest.TestCase):
    def fixture(self):
        return dict(frontier_batches=5,batches=5,stage_timing=dict(count=5,ns={k:10 for k in KEYS},device_interval_is_overlapping=True,scope='score event'))
    def test_accounting(self):
        t=score_timing(self.fixture());self.assertEqual(t['host_api_and_pack_ns'],90)
        s=summarize_score([dict(score_event_timing=t)]*3)
        self.assertEqual(s['waves'],15);self.assertEqual(s['score_device_event_sum_ns'],30)
        self.assertIsNone(s['physical_transfer_duration_ns'])
    def test_bad_count(self):
        d=self.fixture();d['batches']=6
        with self.assertRaises(ValueError):score_timing(d)
    def test_bad_time(self):
        d=self.fixture();d['stage_timing']['ns']['device_interval']=-1
        with self.assertRaises(ValueError):score_timing(d)
    def test_missing_worker(self):
        with self.assertRaises(ValueError):summarize_score([{}, {}, {}])
if __name__=='__main__':unittest.main()
