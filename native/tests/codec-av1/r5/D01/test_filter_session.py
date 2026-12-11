"""Actual owner-thread lifecycle with a filter-provider fixture, no CUDA."""
import threading
from types import SimpleNamespace
import unittest
from filter_session import FilterSession


class GPU:
    def __init__(self,native,events,fail_close=False):
        self.owner=threading.get_ident(); self.events=events; self.count=0; self.failed=False
        self.epoch=SimpleNamespace(active=None); self.filters=SimpleNamespace(chain=None,publication=None)
        self.fail_close=fail_close; self.event('open')
    def event(self,name):
        if threading.get_ident()!=self.owner: raise AssertionError('owner thread drift')
        self.events.append((name,self.owner))
    def close(self,primary=None):
        self.event('close')
        if primary is not None: raise primary
        return dict(context_destroyed=not self.fail_close,cleanup_errors=[],ac=0,
                    loop_filters=dict(calls=dict(deblock=self.count,cdef=self.count,restoration=self.count),
                                      chain_frames=self.count,chain_active=False,publication_pending=False))


class Boundary:
    def __init__(self,native,order,gpu): self.gpu=gpu; self.records=[]
    def begin_frame(self,j,key,reference):
        self.gpu.event('begin'); assert j==len(self.records) and key and reference is None
        self.gpu.epoch.active=j
    def begin_filter_chain(self,*args): self.gpu.filters.chain=True
    def deblock(self,y,*args): self.gpu.event('deblock'); return y+b'd'
    def cdef(self,y,*args): self.gpu.event('cdef'); return y+b'c'
    def restoration(self,y,*args): self.gpu.event('restoration'); return y+b'r'
    def finish_filter_chain(self,*args): self.gpu.filters.chain=None; self.gpu.filters.publication=True
    def publish_frame(self,*args):
        self.gpu.event('publish');self.gpu.epoch.active=None;self.gpu.filters.publication=None
        self.gpu.count+=1;self.records.append({'chain':['d','c','r']})


class SessionTest(unittest.TestCase):
    def make(self,frames=5,window=2,boundary=Boundary,fail_close=False):
        self.events=[]; self.native_threads=[]
        def native(): self.native_threads.append(threading.get_ident()); return object()
        s=FilterSession(frames=frames,window=window,native_factory=native,
            gpu_factory=lambda n:GPU(n,self.events,fail_close),boundary=boundary,order=('deblock','cdef','restoration'))
        self.addCleanup(s.abort); return s
    def frame(self,s,i):
        return s.process(i,b'y',{'blocks':[{'split':False}],'skip_grid':[]},(640,384),cdef=None,restoration=8)
    def test_reuse_and_partial_window(self):
        s=self.make(); p=[self.frame(s,i) for i in range(5)];s.finish()
        self.assertEqual([x[0] for x in p],[b'ydcr']*5)
        self.assertEqual([x[2]['window_start'] for x in p],[0,0,2,2,4])
        self.assertEqual([bool(x[2]['terminal']) for x in p],[False,True,False,True,True])
        self.assertEqual([x[0] for x in self.events].count('open'),3)
        self.assertEqual([x[0] for x in self.events].count('close'),3)
        self.assertEqual(len(set(x[1] for x in self.events)),1)
        self.assertEqual(set(self.native_threads),{self.events[0][1]})
        self.assertNotEqual(self.events[0][1],threading.get_ident())
    def test_four(self):
        s=self.make(frames=4,window=4)
        for i in range(4): _,_,proof=self.frame(s,i)
        s.finish();self.assertEqual(proof['terminal']['loop_filters']['chain_frames'],4)
    def test_order_failure(self):
        s=self.make();self.frame(s,0)
        with self.assertRaisesRegex(ValueError,'picture order'):self.frame(s,2)
        with self.assertRaisesRegex(ValueError,'session closed'):self.frame(s,1)
        self.assertEqual([x[0] for x in self.events].count('close'),1)
    def test_filter_failure(self):
        class Broken(Boundary):
            def cdef(self,*args): raise RuntimeError('filter failure')
        s=self.make(boundary=Broken)
        with self.assertRaisesRegex(RuntimeError,'filter failure'):self.frame(s,0)
        self.assertTrue(s.closed);self.assertEqual(self.events[-1][0],'close')
    def test_close_failure(self):
        s=self.make(fail_close=True);self.frame(s,0)
        with self.assertRaisesRegex(ValueError,'window terminal proof'):self.frame(s,1)
        self.assertTrue(s.closed)
    def test_incomplete(self):
        s=self.make();self.frame(s,0)
        with self.assertRaisesRegex(ValueError,'incomplete'):s.finish()
        self.assertTrue(s.closed);self.assertEqual(self.events[-1][0],'close')
    def test_abort_cleanup_failure(self):
        s=self.make(fail_close=True);self.frame(s,0)
        with self.assertRaisesRegex(ValueError,'abort cleanup proof'):s.abort()
        self.assertTrue(s.closed)
    def test_external_abort(self):
        s=self.make();self.frame(s,0);s.abort();s.abort()
        self.assertEqual([x[0] for x in self.events].count('close'),1)

if __name__=='__main__': unittest.main()
