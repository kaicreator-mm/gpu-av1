import unittest
from hashlib import sha256
from direct_frame_binding import DirectFrameBinding, FRAME

class BindingTests(unittest.TestCase):
    def setUp(self):
        self.src=bytes(FRAME);self.ref=b'\1'*FRAME
        self.b=DirectFrameBinding('handoff.so',self.src,self.ref)
    def test_exact_and_no_roundtrip_claim(self):
        a,b,r=self.b('handoff.so',self.src,self.ref)
        self.assertIs(a,self.src);self.assertIs(b,self.ref);self.b.verify(r)
        self.assertEqual(r['reference_sha256'],sha256(self.ref).hexdigest())
        self.assertEqual((r['handoff_h2d'],r['handoff_d2h']),(0,0))
        self.assertNotIn('context_destroyed',r)
    def test_wrong_lib_or_reference(self):
        with self.assertRaisesRegex(ValueError,'identity'):self.b('other.so',self.src,self.ref)
        with self.assertRaisesRegex(ValueError,'identity'):self.b('handoff.so',self.src,bytes(bytearray(self.ref)))
    def test_replay_and_receipt_drift(self):
        _,_,r=self.b('handoff.so',self.src,self.ref)
        with self.assertRaisesRegex(ValueError,'identity'):self.b('handoff.so',self.src,self.ref)
        r['handoff_h2d']=1
        with self.assertRaisesRegex(ValueError,'receipt'):self.b.verify(r)
    def test_missing_invocation(self):
        with self.assertRaisesRegex(ValueError,'receipt'):self.b.verify({})
    def test_extent(self):
        with self.assertRaisesRegex(ValueError,'extent'):DirectFrameBinding('handoff.so',b'x',self.ref)

if __name__=='__main__':unittest.main()
