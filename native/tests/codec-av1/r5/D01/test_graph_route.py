"""Adapter tests; provider seam is deliberately a fixture, not native execution."""
from pathlib import Path
from types import SimpleNamespace
import tempfile
import unittest
from graph_route import GraphRoute
from stream_output import digest_file


class Filter:
    def __init__(self, native, order, gpu):
        assert gpu is None
        self.steps=[]; self.records=[{'chain':self.steps}]
    def begin_frame(self,*a): self.steps.append('begin')
    def begin_filter_chain(self,*a): pass
    def deblock(self,y,*a): self.steps.append('deblock'); return y+b'd'
    def cdef(self,y,*a): self.steps.append('cdef'); return y+b'c'
    def restoration(self,y,*a): self.steps.append('restoration'); return y+b'r'
    def finish_filter_chain(self,*a): pass
    def publish_frame(self,*a): self.steps.append('publish')


class GraphTest(unittest.TestCase):
    def setUp(self):
        self.g=GraphRoute.__new__(GraphRoute)
        self.g.device=False
        self.g.batch=object(); self.g.graph=object(); self.g.paths={'bridge':Path('bridge')}
        self.g.entropy=SimpleNamespace(encode=lambda fn:(fn(),{'entropy':'fixture'}))
        self.g.boundary=Filter; self.g.order=('deblock','cdef','restoration')
        self.ledger={'blocks':[{'split':False}],'skip_grid':[]}
        self.projection=dict(regions=300,evaluated=900,graph_computes=600,graph_commits=300,graph_proofs=900,graph_retired=900)
        self.plan=SimpleNamespace(index=1,generation=1,key=False)
        self.calls=[]
        def inter(raw,ref,native,batch,graph,bridge,**kw):
            self.calls.append(('inter',ref,batch,graph,bridge)); return b'tile',b'y',self.ledger,self.projection
        self.g.encode_inter=inter
        self.chain=SimpleNamespace(get=lambda i,g:b'ref')
    def run_graph(self):
        return self.g.encode(b'raw',self.plan,self.chain,object(),(640,384),cdef=None,restoration=8,
                             encode_frame=lambda *a,**kw:(b'key',b'y',self.ledger))
    def test_inter(self):
        t,y,_,p=self.run_graph(); self.assertEqual((t,y),(b'tile',b'ydcr'))
        self.assertEqual(self.calls,[('inter',b'ref',self.g.batch,self.g.graph,Path('bridge'))])
        self.assertEqual(p['filters'],['begin','deblock','cdef','restoration','publish'])
    def test_key(self):
        self.plan.key=True; self.assertEqual(self.run_graph()[0],b'key'); self.assertEqual(self.calls,[])
    def test_proof_drift(self):
        self.projection['graph_proofs']=899
        with self.assertRaisesRegex(ValueError,'proof extent'): self.run_graph()
    def test_budget(self):
        self.projection['evaluated']=1201
        with self.assertRaisesRegex(ValueError,'work budget'): self.run_graph()
    def test_failure_no_fallback(self):
        def fail(*a,**kw): raise RuntimeError('provider failed')
        self.g.encode_inter=fail
        with self.assertRaisesRegex(RuntimeError,'provider failed'): self.run_graph()
    def test_asset_drift(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'asset'; p.write_bytes(b'one'); self.g.paths={'bridge':p};self.g.identity={'bridge':digest_file(p)}
            self.g.check_identity();p.write_bytes(b'two')
            with self.assertRaisesRegex(ValueError,'asset drift'): self.g.check_identity()


if __name__=='__main__': unittest.main()
