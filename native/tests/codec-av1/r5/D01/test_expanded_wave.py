import unittest,os,struct
from dataclasses import replace
from pathlib import Path
from types import SimpleNamespace
from candidate_frontier import Request
from expanded_wave import pack,Wave32,scan_tables,MAX_IN,MAX_OUT
from wide_reference import FRAME
class Wave(unittest.TestCase):
    def test_max_wave_and_identity(self):
        scans=scan_tables(Path(os.environ['D01_SPEC']))
        frame=bytes([73])*FRAME
        req=[]
        for t in range(3):
            for p in range(3):
                n=64 if p==0 else 32
                v=[0]*min(n,32)**2;v[scans[n][31]]=255
                z=v.copy();z[scans[n][1]]=-127
                req.append(Request(1,0,0,p,p,n,8,bytes([73])*n*n,bytes([100+t])*n*n,(tuple(v),tuple(z)),(64,(0,t*16),t),0))
        req=tuple(req)
        def validate(v,n):
            self.assertEqual(len(v),min(n,32)**2)
            self.assertTrue(all(abs(v[i])<=255 for i in scans[n][1:]))
        raw,length,tickets,expanded=pack(req,scans,validate,frame,1)
        self.assertEqual((len(tickets),expanded),(18,18));self.assertLessEqual(len(raw),MAX_IN);self.assertLessEqual(length,MAX_OUT)
        for i,t in enumerate(tickets):
            h=struct.unpack_from('<6I',raw,24*i)
            self.assertEqual(h[1],t.local);self.assertEqual(h[3],t.offset)
            self.assertEqual(struct.unpack_from('<ii',raw,h[0]),(t.request.size,8))
        for bad in (req+(req[0],), (replace(req[0],src=bytes(4096)),)+req[1:], (replace(req[0],frame=2),)+req[1:], (req[0],req[0]),(req[1],req[0])):
            with self.assertRaises((RuntimeError,ValueError)):pack(bad,scans,validate,frame,1)
        w=Wave32.__new__(Wave32);w.failed=False;token=object()
        w.pending=[token,req[:2],tuple(range(4)),0,0]
        self.assertEqual(w.consume(token,req[0]),[0,1]);self.assertEqual(w.consume(token,req[1]),[2,3]);self.assertIsNone(w.pending)
        w.pending=[token,req[:2],tuple(range(4)),0,0]
        with self.assertRaises(ValueError):w.consume(token,req[1])
        self.assertTrue(w.failed)
