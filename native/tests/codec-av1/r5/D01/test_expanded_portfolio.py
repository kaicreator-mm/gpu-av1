import random,unittest,os
from pathlib import Path
from expanded_score import scan_tables
from expanded_portfolio import vectors,MODES
class Portfolio(unittest.TestCase):
    def test_candidates(self):
        rng=random.Random(125)
        total=0
        for n,s in scan_tables(Path(os.environ['D01_SPEC'])).items():
            for _ in range(40):
                full=[0]*min(n,32)**2;full[0]=rng.randrange(-1023,1024)
                for p in s[1:]:full[p]=rng.randrange(-255,256)
                for mode in MODES:
                    a,vs=vectors(full,n,full[0],s,mode)
                    self.assertEqual(a[0],full[0]);self.assertEqual(vs[-1],full)
                    self.assertEqual(len(vs),2)
                    for v in vs:
                        self.assertEqual(v[0],full[0])
                        self.assertTrue(all(abs(x)<=abs(y) and x*y>=0 for x,y in zip(v,full)))
                    if mode=='strong12':self.assertLessEqual(sum(v!=0 for v in vs[0][1:]),12)
                    total+=1
        self.assertEqual(total,360)
    def test_zero_and_invalid(self):
        s=tuple(range(32));v=[0]*256
        for m in MODES:self.assertEqual(vectors(v,16,0,s,m),(v,[]))
        with self.assertRaises(ValueError):vectors(v,16,0,s,'invalid')
