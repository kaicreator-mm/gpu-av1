import unittest
from numeric_contract import NumericKey,Consumer,Arena
class Tests(unittest.TestCase):
    def setUp(self):
        self.a=Arena(1,0,2,32)
        self.k=NumericKey.make(1,0,208,16,bytes(256),bytes([1])*256,True)
        self.c=Consumer(1,0,0,0,0,0,16,0)
        self.d=Consumer(1,1,1,2,0,0,16,3)
    def test_shared_and_release(self):
        a=self.a;h=a.admit(self.k,self.c,16);self.assertEqual(h,a.admit(self.k,self.d,16))
        a.begin(h);a.publish(h,b"numeric")
        for c in (self.d,self.c):
            self.assertEqual(a.acquire(h,c),b"numeric")
            with self.assertRaisesRegex(RuntimeError,"early release"):a.release(h)
            a.complete(h,c)
        a.release(h);a.close();self.assertEqual(a.peak,16)
    def test_identity_and_generation(self):
        a=self.a;h=a.admit(self.k,self.c,16);a.begin(h);a.publish(h,b"x");a.acquire(h,self.c);a.complete(h,self.c);a.release(h)
        h2=a.admit(self.k,self.d,16);self.assertNotEqual(h,h2)
        with self.assertRaisesRegex(RuntimeError,"stale"):a.begin(h)
        with self.assertRaisesRegex(RuntimeError,"duplicate consumer"):a.admit(self.k,self.d,16)
    def test_backpressure_and_epoch(self):
        a=self.a;h=a.admit(self.k,self.c,32)
        k=NumericKey.make(1,0,208,16,bytes(256),bytes([2])*256,True)
        with self.assertRaisesRegex(RuntimeError,"backpressure"):a.admit(k,self.d,1)
        with self.assertRaisesRegex(RuntimeError,"epoch"):a.admit(NumericKey.make(2,1,208,16,bytes(256),bytes(256),True),self.d,1)
        with self.assertRaisesRegex(RuntimeError,"unready"):a.acquire(h,self.c)
        with self.assertRaisesRegex(RuntimeError,"live arena"):a.close()
    def test_failed_admission_and_completion(self):
        a=self.a;h=a.admit(self.k,self.c,16);a.begin(h)
        with self.assertRaisesRegex(RuntimeError,"duplicate producer"):a.begin(h)
        with self.assertRaisesRegex(RuntimeError,"invalid numeric"):a.publish(h,b"x"*17)
        a.publish(h,b"x")
        with self.assertRaisesRegex(RuntimeError,"unadmitted"):a.acquire(h,self.d)
        a.acquire(h,self.c);a.complete(h,self.c)
        with self.assertRaisesRegex(RuntimeError,"not active"):a.complete(h,self.c)
        a.release(h);a.close()
    def test_numeric_identity(self):
        def key(q=208,ref=0,p=1,zero=True):return NumericKey.make(1,ref,q,16,bytes(256),bytes([p])*256,zero)
        self.assertEqual(key(),self.k)
        for k in (key(q=209),key(ref=None),key(p=2),key(zero=False)):self.assertNotEqual(k,self.k)
if __name__=="__main__":unittest.main(verbosity=2)
