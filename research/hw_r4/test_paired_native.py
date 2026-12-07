import unittest
from paired_native import ORDER, NUMERIC, summarize

class PairedTest(unittest.TestCase):
    def setUp(self):
        self.rows=[dict(mode=m,wall_ns=t,artifacts={"ivf":"a"},
                        stats=dict.fromkeys(NUMERIC,1)|{"wall_ns":t})
                   for m,t in zip(ORDER,(10,20,20,10))]
    def test_both_directions(self):
        self.assertEqual(summarize(self.rows)["paired_serial_over_continuous"],[.5,.5])
    def test_reject_order(self):
        self.rows[0]["mode"]="continuous"
        with self.assertRaisesRegex(RuntimeError,"order"): summarize(self.rows)
    def test_reject_output(self):
        self.rows[1]["artifacts"]["ivf"]="b"
        with self.assertRaisesRegex(RuntimeError,"output"): summarize(self.rows)
    def test_reject_work(self):
        self.rows[1]["stats"]["ac"]=2
        with self.assertRaisesRegex(RuntimeError,"workload"): summarize(self.rows)
    def test_reject_incomplete(self):
        with self.assertRaisesRegex(RuntimeError,"incomplete"): summarize(self.rows[:3])
    def test_reject_invalid_time(self):
        self.rows[0]["wall_ns"]=0
        with self.assertRaisesRegex(RuntimeError,"timing"): summarize(self.rows)
if __name__=="__main__": unittest.main()
