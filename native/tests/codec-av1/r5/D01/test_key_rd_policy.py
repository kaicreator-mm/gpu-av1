import unittest
from types import SimpleNamespace
from key_rd_policy import KeyRD,check_key_rd
class Policy(unittest.TestCase):
    def test_key_only_and_restore(self):
        n=SimpleNamespace(qindex=8,rd_lambda=0.5)
        calls=[]
        class Provider:
            def __getattr__(self,k):return getattr(n,k)
        p=Provider()
        def encode(raw,i,provider,*a,**kw):
            calls.append((i,provider.qindex,provider.rd_lambda))
            return i
        k=KeyRD(n,64,encode)
        self.assertEqual(k(b'',0,p),0);self.assertEqual(n.rd_lambda,0.5)
        self.assertEqual(k(b'',1,p,reference=b'a'),1)
        self.assertEqual(calls,[(0,8,32.),(1,8,.5)])
        self.assertEqual(k.finish(2)['inter_frames'],1)
    def test_full_fixed_q8_weight(self):
        n=SimpleNamespace(qindex=8,rd_lambda=.5)
        k=KeyRD(n,64,lambda raw,i,p,**kw:p.rd_lambda,64)
        self.assertEqual(k(b'',0,n),32.)
        self.assertEqual(k(b'',1,n,reference=b'a'),32.)
        self.assertEqual(n.rd_lambda,.5)
        self.assertEqual(k.finish(2)['inter_lambda'],32.)
        with self.assertRaises(ValueError):check_key_rd(1,8,120,64)
    def test_fail_closed(self):
        n=SimpleNamespace(qindex=8,rd_lambda=.5)
        def fail(*a,**kw):raise RuntimeError('encode failed')
        k=KeyRD(n,64,fail)
        with self.assertRaises(RuntimeError):k(b'',0,n)
        self.assertEqual(n.rd_lambda,.5)
        with self.assertRaises(ValueError):k(b'',0,n)
        for scale,q,gop in ((64,32,120),(64,8,None),(True,8,120),(16,8,120)):
            with self.assertRaises(ValueError):check_key_rd(scale,q,gop)
