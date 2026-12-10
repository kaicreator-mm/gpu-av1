"""Explicit physical-route contract tests; never initialize CUDA."""
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
import tempfile
import unittest
import test_graph_route as fixtures


class GPU:
    def __init__(self):
        self.closes=[]; self.metrics=dict(context_destroyed=True,cleanup_errors=[],ac=0,
            loop_filters=dict(calls=dict(deblock=1,cdef=1,restoration=1),publication_pending=False))
    def close(self,primary=None):
        self.closes.append(primary)
        if primary is not None: raise primary
        return self.metrics


class MixedTest(unittest.TestCase):
    def setUp(self):
        self.case=fixtures.GraphTest(); self.case.setUp(); self.g=self.case.g
        self.g.device=True; self.gpu=GPU(); self.g.gpu_factory=lambda *a:self.gpu
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        p=Path(self.tmp.name)/'filter.cubin';p.write_bytes(b'fixture')
        self.g.paths.update(cubin=Path('projection.cubin'),resident=Path('resident.so'),handoff=Path('handoff.so'),filter_cubin=p)
        self.projection=self.case.projection
        self.projection.update(ready=900,device=dict(closed=1,waves=300,items=900,h2d=737280+40*900,launches=900,proofs=300),handoff=dict(context_destroyed=1))
        self.calls=[]
        def inter(*a,**kw):
            self.calls.append(kw);return b'tile',b'y',self.case.ledger,self.projection
        self.g.encode_inter=inter
        gpu=self.gpu
        class MixedFilter(fixtures.Filter):
            def __init__(self,native,order,actual):
                if actual is not gpu: raise AssertionError('GPU identity')
                super().__init__(native,order,None)
        self.g.boundary=MixedFilter
    def test_inter_physical(self):
        _,y,_,proof=self.case.run_graph();self.assertEqual(y,b'ydcr')
        self.assertEqual(self.calls,[dict(restoration=8,cubin=Path('projection.cubin'),resident=Path('resident.so'),handoff_lib=Path('handoff.so'))])
        self.assertEqual(self.gpu.closes,[None]);self.assertTrue(proof['filter_device']['context_destroyed'])
    def test_key_filter_only(self):
        self.case.plan.key=True;_,_,_,proof=self.case.run_graph()
        self.assertIsNone(proof['projection']);self.assertFalse(self.calls);self.assertEqual(self.gpu.closes,[None])
    def test_resident_failure(self):
        self.projection['device']['closed']=0
        with self.assertRaisesRegex(ValueError,'resident projection terminal proof'): self.case.run_graph()
        self.assertEqual(self.gpu.closes,[])
    def test_filter_cleanup(self):
        self.gpu.metrics['cleanup_errors']=['failure']
        with self.assertRaisesRegex(ValueError,'physical filter terminal proof'): self.case.run_graph()
        self.assertEqual(self.gpu.closes,[None])
    def test_filter_failure(self):
        with patch.object(self.g.boundary,'cdef',side_effect=RuntimeError('filter failed')):
            with self.assertRaisesRegex(RuntimeError,'filter failed'): self.case.run_graph()
        self.assertEqual(len(self.gpu.closes),1);self.assertIsInstance(self.gpu.closes[0],RuntimeError)
    def test_missing_physical_proof(self):
        self.projection['handoff']=None
        with self.assertRaisesRegex(ValueError,'resident projection terminal proof'): self.case.run_graph()
    def test_no_physical_in_cpu(self):
        self.g.device=False
        with self.assertRaisesRegex(ValueError,'unexpected physical projection'): self.case.run_graph()

    def test_resident_window_frame_receipt(self):
        events=[];original=object()
        self.g.projection_module=SimpleNamespace(Portfolio=original)
        self.g.resident_window=SimpleNamespace(portfolio_factory=lambda cls:events.append(cls) or 'adapter')
        self.projection['device'].pop('closed')
        self.projection['device'].update(frame_complete=1,reference_reused=1,h2d=368640+40*900)
        self.case.run_graph();self.assertEqual(events,[original]);self.assertIs(self.g.projection_module.Portfolio,original)
        self.projection['device']['h2d']+=368640
        with self.assertRaisesRegex(ValueError,'resident projection terminal proof'):self.case.run_graph()
    def test_resident_window_key_flush(self):
        events=[];self.g.resident_window=SimpleNamespace(flush=lambda:events.append('flush'))
        self.case.plan.key=True;self.case.run_graph();self.assertEqual(events,['flush'])

    def test_direct_resident_binding(self):
        from direct_frame_binding import FRAME
        source=bytes(FRAME);ref=b'\1'*FRAME;original=object();handoff=object()
        self.g.projection_module=SimpleNamespace(Portfolio=original,handoff=handoff)
        self.g.resident_window=SimpleNamespace(portfolio_factory=lambda cls:'adapter')
        self.g.direct_handoff=True;self.case.chain.get=lambda *a:ref
        self.projection['device'].pop('closed')
        self.projection['device'].update(frame_complete=1,reference_reused=0)
        def inter(raw,r,*a,**kw):
            x,y,h=self.g.projection_module.handoff(kw['handoff_lib'],raw,r)
            self.assertIs(x,source);self.assertIs(y,ref)
            self.projection['handoff']=h
            return b'tile',b'y',self.case.ledger,self.projection
        self.g.encode_inter=inter
        def run():
            return self.g.encode(source,self.case.plan,self.case.chain,object(),(640,384),cdef=None,restoration=8,encode_frame=None)
        result=run();self.assertEqual(result[3]['projection']['handoff']['mode'],'direct_resident_binding')
        self.assertIs(self.g.projection_module.Portfolio,original);self.assertIs(self.g.projection_module.handoff,handoff)
        self.g.encode_inter=lambda *a,**kw:(b'tile',b'y',self.case.ledger,self.projection)
        with self.assertRaisesRegex(ValueError,'direct frame receipt'):run()
        self.assertIs(self.g.projection_module.handoff,handoff)

if __name__=='__main__': unittest.main()
