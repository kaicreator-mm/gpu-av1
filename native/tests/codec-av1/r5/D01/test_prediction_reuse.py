import unittest
from types import SimpleNamespace
from prediction_reuse import PredictionReuse

class Graph:
    def execute(self,p,x,y,size,blocks,select,commit,**kw):
        r=select();commit(r);return {'proofs':3}

class Portfolio:
    def __init__(self,bridge,cubin,q,ap,ac,resident=None,source=None,reference=None):
        self.ap=ap;self.vectors=[(0,0),(1,-2)]

class PredictionTests(unittest.TestCase):
    def setUp(self):
        self.ref=bytes(368640);self.native=SimpleNamespace(geometry=(640,384),predict_partition=lambda *a: self.fail('original subpel'))
        self.ap=SimpleNamespace(reference_prediction=lambda *a:self.fail('original integer'))
        self.s=PredictionReuse();self.frame=self.s.frame(Graph(),self.native,self.ref)
        self.p=self.frame.portfolio_factory(Portfolio)(None,None,208,self.ap,None,reference=self.ref)
        self.blocks=[(bytes(1536),bytes([3])*1024+bytes([4])*256+bytes([5])*256),(bytes(1536),bytes([6])*1024+bytes([7])*256+bytes([8])*256)]
    def test_reuse_and_restore(self):
        old=(self.ap.reference_prediction,self.native.predict_partition);commits=[]
        def choose():
            a=self.ap.reference_prediction(self.ref,(640,384),0,64,96,32,(0,0));a[0]=9
            self.assertEqual(self.ap.reference_prediction(self.ref,(640,384),0,64,96,32),[3]*1024)
            self.assertEqual(self.native.predict_partition(self.ref,(640,384),1,2,3,32,(1,-2)),[7]*256)
            return 7
        self.assertEqual(self.frame.execute(self.p,2,3,32,self.blocks,choose,commits.append),{'proofs':3})
        self.assertEqual(commits,[7]);self.assertEqual((self.ap.reference_prediction,self.native.predict_partition),old)
        r=self.s.finish();self.assertEqual((r['regions'],r['integer_hits'],r['subpel_hits'],r['peak_entries']),(1,2,1,6))
    def test_reference_identity_failure_latches(self):
        old=self.ap.reference_prediction
        def choose():return self.ap.reference_prediction(bytes(bytearray(self.ref)),(640,384),0,64,96,32)
        with self.assertRaisesRegex(ValueError,'identity'):self.frame.execute(self.p,2,3,32,self.blocks,choose,None)
        self.assertIs(self.ap.reference_prediction,old)
        with self.assertRaisesRegex(ValueError,'unavailable'):self.s.finish()
    def test_missing_vector_rejected(self):
        def choose():return self.native.predict_partition(self.ref,(640,384),0,2,3,32,(1,2))
        with self.assertRaisesRegex(ValueError,'unprepared'):self.frame.execute(self.p,2,3,32,self.blocks,choose,None)
    def test_geometry_and_interpolation_route(self):
        def choose():return self.ap.reference_prediction(self.ref,(640,384),1,32,48,16,(1,-2))
        with self.assertRaisesRegex(ValueError,'interpolation'):self.frame.execute(self.p,2,3,32,self.blocks,choose,None)
    def test_constructor_reference_mismatch(self):
        with self.assertRaisesRegex(ValueError,'reference binding'):self.frame.portfolio_factory(Portfolio)(None,None,208,self.ap,None,reference=b'\1'*368640)
    def test_bad_extent(self):
        with self.assertRaisesRegex(ValueError,'block binding'):self.frame.execute(self.p,2,3,32,[self.blocks[0],(b'x',b'x')],None,None)
if __name__=='__main__':unittest.main()
