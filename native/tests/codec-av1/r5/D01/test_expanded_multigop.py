import os,unittest,copy,hashlib
from pathlib import Path
from expanded_source import verify_source,segment,open_slice,FRAME,HASHES,verify_segment
from expanded_multigop import preflight,PLAN
from expanded_gop_witness import WitnessOutput
from tempfile import TemporaryDirectory
class Distinct(unittest.TestCase):
    def test_actual_source_windows(self):
        c,inv=preflight(Path(os.environ['D01_EXPANDED_NATIVE_MANIFEST']))
        self.assertEqual([s['segment_sha256'] for s in inv['segments']],list(HASHES))
        self.assertEqual(PLAN['placements'],[0,1,2])
        for i in range(3):
            s=segment(i);h=hashlib.sha256()
            with open_slice(s) as f:
                for _ in range(120):h.update(f.read(FRAME))
                self.assertEqual(f.read(1),b'')
            self.assertEqual(h.hexdigest(),HASHES[i])
        bad=copy.deepcopy(segment(1));bad['first']=0
        with self.assertRaises(ValueError):verify_segment(bad)
        with self.assertRaises(ValueError):
            with open_slice(segment(1)) as f:f.read(FRAME+1)
    def test_distinct_prefix_boundary(self):
        with TemporaryDirectory() as d:
            p=Path(d)
            with self.assertRaises(ValueError):WitnessOutput(p/'legacy',prefix=(),width=64,height=64,fps=30,frames=120,context={})
            x=WitnessOutput(p/'distinct',prefix=(),distinct=True,width=64,height=64,fps=30,frames=120,context={})
            with self.assertRaises(ValueError):x.append_committed(0,b'x',bytes(6144),False)
            self.assertTrue(x.failed)
