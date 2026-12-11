import unittest,copy
from expanded_fast_partition import accept_unsplit
class Partition(unittest.TestCase):
    def test_gate(self):
        p=[dict(plane=i,size=n,sse=n*n*100) for i,n in enumerate((64,32,32))]
        self.assertTrue(accept_unsplit(p))
        for i in range(3):
            v=copy.deepcopy(p);v[i]['sse']+=1
            self.assertFalse(accept_unsplit(v))
    def test_invalid(self):
        p=[dict(plane=i,size=n,sse=0) for i,n in enumerate((64,32,32))]
        for k,v in (('plane',1),('size',32),('sse',-1),('sse',True)):
            q=copy.deepcopy(p);q[0][k]=v
            with self.assertRaises(ValueError):accept_unsplit(q)
