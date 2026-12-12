import unittest
import ctypes as C
from pathlib import Path
from threading import get_ident
from types import SimpleNamespace
from resident_window import ResidentWindow, NativeResidentAPI, FRAME

class API:
    def __init__(self,path):self.owner=None;self.active=False;self.closed=0;self.calls=[];self.fail=False;self.bad=False
    def check(self):
        if self.owner is None:self.owner=get_ident()
        assert self.owner==get_ident()
    def open(self,cubin,src,ref,limit):self.check();self.calls.append('open');self.frames=0;self.total=[0]*6;self.reuses=0;self.ref=None;return self.begin(src,ref)
    def begin(self,src,ref):
        self.check();self.calls.append('begin');self.reused=int(self.ref==ref);self.ref=ref;self.active=True;self.waves=0;self.items=0;return 0
    def run(self,req,desc,out,count):
        self.check();self.waves+=1;self.items+=count;return int(self.fail)
    def end(self):
        self.check();self.calls.append('end');self.frames+=1;self.reuses+=self.reused;self.active=False
        v=[self.waves,self.items,(2-self.reused)*FRAME+40*self.items,self.items*4,3*self.waves,self.waves]
        self.total=[a+b for a,b in zip(self.total,v)];return 0,v+[100,50,10,1,self.reused,self.frames]
    def close(self):
        self.check();self.calls.append('close');self.closed+=1;return int(self.fail),self.total+[100,50,10,1,self.reuses,self.frames+(1 if self.bad else 0)]

class WindowTests(unittest.TestCase):
    def make(self,limit=2):
        w=ResidentWindow('dummy',Path('cubin'),limit,api_factory=API);self.addCleanup(w.abort);return w
    def frame(self,w,src,ref):
        w.begin(src,ref)
        for _ in range(300):w.run(w,None,None,None,2)
        return w.end()
    def test_two_windows_and_reference_reuse(self):
        w=self.make();a=bytes(FRAME);b=b'\1'*FRAME
        rows=[self.frame(w,a,r) for r in (a,a,b)];r=w.finish()
        self.assertEqual([x['reference_reused'] for x in rows],[0,1,0]);self.assertEqual((r['frames'],r['windows'],r['reference_reuses'],r['context_destroyed']),(3,2,1,2))
        self.assertEqual(r['h2d'],5*FRAME+3*600*40);self.assertNotEqual(w.api.owner,get_ident())
    def test_key_boundary_flush(self):
        w=self.make(4);a=bytes(FRAME);self.frame(w,a,a);w.flush();self.frame(w,a,a);r=w.finish();self.assertEqual((r['windows'],r['reference_reuses']),(2,0))
    def test_failure_close(self):
        w=self.make();a=bytes(FRAME);w.begin(a,a);w.api.fail=True
        with self.assertRaisesRegex(ValueError,'wave execution'):w.run(w,None,None,None,1)
        w.abort();self.assertEqual(w.api.closed,1)
    def test_wrong_aggregate(self):
        w=self.make();a=bytes(FRAME);self.frame(w,a,a);w.api.bad=True
        with self.assertRaisesRegex(ValueError,'close proof'):w.finish()
        self.assertTrue(w.closed)
    def test_portfolio_reuses_original_methods(self):
        w=self.make();a=bytes(FRAME);ap=SimpleNamespace(candidates=lambda:None)
        class Original:
            def __enter__(self):return self
            def prepare(self):return 'original'
        p=w.portfolio_factory(Original)(None,Path('cubin'),208,ap,None,resident='x',source=a,reference=a)
        with p:
            self.assertEqual(p.prepare(),'original');self.assertIs(p.orig,ap.candidates)
            for _ in range(300):p.run(p.handle,None,None,None,2)
            p.stats.update(waves=300,ready=600)
        self.assertEqual(p.device_stats['frame_complete'],1);self.assertEqual(w.finish()['frames'],1)
    def test_incomplete_frame(self):
        w=self.make();a=bytes(FRAME);w.begin(a,a);w.run(w,None,None,None,1)
        with self.assertRaisesRegex(ValueError,'frame evidence'):w.end()
        w.abort();self.assertEqual(w.api.closed,1)

    def test_reference_reuse_must_match_actual_bytes(self):
        w=self.make(4);a=bytes(FRAME);b=b'\1'*FRAME
        self.frame(w,a,a);w.begin(a,b)
        for _ in range(300):w.run(w,None,None,None,2)
        original=w.api.end
        def wrong():
            rc,z=original();z[10]=1;z[2]-=FRAME;return rc,z
        w.api.end=wrong
        with self.assertRaisesRegex(ValueError,'observed work drift'):w.end()
        w.abort();self.assertEqual(w.api.closed,1)
    def test_items_must_match_observed_dispatch(self):
        w=self.make();a=bytes(FRAME);w.begin(a,a)
        for _ in range(300):w.run(w,None,None,None,2)
        original=w.api.end
        def wrong():
            rc,z=original();z[1]+=1;z[2]+=40;return rc,z
        w.api.end=wrong
        with self.assertRaisesRegex(ValueError,'observed work drift'):w.end()
        w.abort()
    def test_resource_limit_on_frame_receipt(self):
        w=self.make();a=bytes(FRAME);w.begin(a,a)
        for _ in range(300):w.run(w,None,None,None,2)
        original=w.api.end
        def wrong():
            rc,z=original();z[6]=64*1024**2+1;return rc,z
        w.api.end=wrong
        with self.assertRaisesRegex(ValueError,'resource extent'):w.end()
        w.abort()
    def test_returned_receipt_isolated(self):
        w=self.make(4);a=bytes(FRAME);r=self.frame(w,a,a);r['items']=0
        self.assertEqual(w.finish()['frames'],1)
    def test_extra_wave_not_dispatched(self):
        w=self.make();a=bytes(FRAME);w.begin(a,a)
        for _ in range(300):w.run(w,None,None,None,2)
        with self.assertRaisesRegex(ValueError,'wave binding'):w.run(w,None,None,None,2)
        self.assertEqual(w.api.waves,300);w.abort()
    def test_native_bytes_buffer_no_copy_binding(self):
        src=bytes(range(256))*(FRAME//256);ref=bytes(reversed(range(256)))*(FRAME//256)
        api=NativeResidentAPI.__new__(NativeResidentAPI);api.handle=C.c_void_p()
        addr=lambda b:C.cast(C.c_char_p(b),C.c_void_p).value
        seen=[]
        def check(a,b,n):
            self.assertEqual((C.cast(a,C.c_void_p).value,C.cast(b,C.c_void_p).value),(addr(src),addr(ref)))
            self.assertEqual(C.string_at(a,n),src);self.assertEqual(C.string_at(b,n),ref);seen.append(n);return 0
        api._open=lambda cubin,a,b,n,limit,h:check(a,b,n)
        api._begin=lambda handle,a,b,n:check(a,b,n)
        self.assertEqual(api.open(Path('cubin'),src,ref,2),0)
        self.assertEqual(api.begin(src,ref),0);self.assertEqual(seen,[FRAME,FRAME])
        with self.assertRaisesRegex(ValueError,'ABI frames'):api.begin(bytearray(src),ref)

if __name__=='__main__':unittest.main()
