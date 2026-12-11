import unittest,random
from expanded_fast import single_ticket
from expanded_portfolio import vectors
class Fast(unittest.TestCase):
    def test_retained_candidate(self):
        rng=random.Random(29)
        for n in (16,32,64):
            scan=tuple(range(32))
            for _ in range(100):
                full=[0]*min(n,32)**2
                for p in scan:full[p]=rng.randint(-255,255)
                dc,vs=single_ticket(full,n,full[0],scan)
                a,b=vectors(full,n,full[0],scan,'strong12')
                self.assertEqual((dc,vs),(a,b[:1]))
    def test_zero(self):
        v=[0]*256;self.assertEqual(single_ticket(v,16,0,tuple(range(32))),(v,[]))
