import itertools,unittest
from test_byte_pixels import ap
from test_gpu_av1_file_cli import FileTests
from gpu_av1_cli import read_config
class Distinct(unittest.TestCase):
    def test_selection(self):
        alphabet=[(0,0),(16,0),(0,16)]
        for size in (1,2,3):
            for vectors in itertools.product(alphabet,repeat=size):
                distinct=ap.distinct_motion_trials(vectors)
                self.assertEqual(distinct,list(dict.fromkeys(vectors)))
                for scores in itertools.product(range(3),repeat=3):
                    score=dict(zip(alphabet,scores))
                    self.assertEqual(min(vectors,key=lambda v:(score[v],v)),min(distinct,key=lambda v:(score[v],v)))
        with self.assertRaises(RuntimeError):ap.distinct_motion_trials([(0,0)]*4)
        with self.assertRaises(RuntimeError):ap.distinct_motion_trials([(True,0)])
class Manifest(FileTests):
    def test_dedup_scope(self):
        self.c.update(gop=120,route='rolling-motion',batch_score=True,resident_score=True,byte_pixels=True,motion_trials=True,motion_dedup=True)
        with self.assertRaisesRegex(ValueError,'motion dedup scope'):read_config(self.manifest,self.write())
        self.c['leaf_reuse']=True
        self.assertIs(read_config(self.manifest,self.write())['motion_dedup'],True)
