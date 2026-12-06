"""Numerical cache is scoped to one inter prediction portfolio, not entropy."""
import argparse,sys,unittest
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute
import adaptive_partition as ap
import tx_tree as tree
from test_candidate_frontier import FrontierEmulator
import adaptive_gpu as gpu
G=(640,384)
def stats():return dict(portfolios=0,requests=0,hits=0,misses=0,ac_avoided=0,ac_computed=0,peak_entries=0)
def pixels(n,salt=0):return [(128+((x*13+y*29+salt)%61)-30) for y in range(n) for x in range(n)]
class Units(unittest.TestCase):
    def setUp(self):self.n=NativeCPU(LIB,G,qindex=160)
    def compare(self,native,root=64):
        t=ap.Trial([],{},G,0,0,1);src=pixels(root);pred=[128]*(root*root)
        old=tree.options(t,native,src,pred,0,0,root,0,(root,(0,0)))
        native.tx_numeric_reuse=stats()
        try:
            with patch.object(ap,'finish_candidates',wraps=ap.finish_candidates) as f:
                new=tree.options(t,native,src,pred,0,0,root,0,(root,(0,0)))
            r=native.tx_numeric_reuse.copy();self.assertEqual(old,new);self.assertEqual(f.call_count,r['requests'])
            self.assertEqual((r['requests'],r['misses'],r['hits'],r['peak_entries']),(48,20,28,20) if root==64 else (4,4,0,4));self.assertEqual(r['portfolios'],1)
            if root==64:self.assertGreater(r['ac_avoided'],0)
            return r
        finally:del native.tx_numeric_reuse
    def test_coarse_error_shapes(self):
        from tx_tree import refinement_shapes
        def coarse(errors):return dict(tree_parts=[(0,0,32,dict(sse=s*1024)) for s in errors])
        split=(None,)*4
        self.assertEqual(refinement_shapes(coarse([0,63,1,0])),[])
        self.assertEqual(refinement_shapes(coarse([64,64,2,0])),[(split,None,None,None)])
        self.assertEqual(refinement_shapes(coarse([64,81,2,0])),[(None,split,None,None)])
        self.assertEqual(refinement_shapes(coarse([64,81,64,0])),[(split,)*4])
    def test_coarse_error_portfolio(self):
        t=ap.Trial([],{},G,0,0,1);src=pixels(64);pred=[128]*4096
        self.n.tx_numeric_reuse=stats()
        full=tree.options(t,self.n,src,pred,0,0,64,0,(64,(0,0)))
        self.n.tx_numeric_reuse=stats();self.n.tx_prune_stats=dict(portfolios=0,full_shapes=0,evaluated_shapes=0,root64=0,refined64=0)
        pruned=tree.options(t,self.n,src,pred,0,0,64,0,(64,(0,0)))
        self.assertEqual(pruned[0],full[0]);self.assertTrue(all(c in full for c in pruned));self.assertLessEqual(len(pruned),2)
        self.assertEqual(self.n.tx_prune_stats['evaluated_shapes'],len(pruned));self.assertEqual(self.n.tx_prune_stats['full_shapes'],6)
        self.assertLess(self.n.tx_numeric_reuse['requests'],48)
    def test_coarse_error_guard(self):
        with patch.dict('os.environ',{'GPU_AV1_TX_SEARCH':'coarse-error'}),self.assertRaisesRegex(RuntimeError,'TX search'):execute(None,None,self.n,None)
    def test_cpu_exact(self):self.compare(self.n)
    def test_root32(self):self.compare(self.n,32)
    def test_child_wave_exact(self):
        FrontierEmulator.native=self.n;FrontierEmulator.broken=None
        with patch.object(gpu,'Device',FrontierEmulator),patch.dict('os.environ',{'GPU_AV1_EXPERIMENTAL_FRONTIER':'1','GPU_AV1_EXPERIMENTAL_CHILD_WAVES':'1'}):
            d=gpu.AdaptiveGPU(b'fake',self.n)
            try:self.compare(d)
            finally:d.close()
    def test_portfolio_isolation(self):
        t=ap.Trial([],{},G,0,0,1);pred=[128]*4096;self.n.tx_numeric_reuse=stats()
        for salt in (0,1):
            src=pixels(64,salt);r=tree.options(t,self.n,src,pred,0,0,64,0,(64,(0,0)))
            del self.n.tx_numeric_reuse;expected=tree.options(t,self.n,src,pred,0,0,64,0,(64,(0,0)));self.assertEqual(r,expected);self.n.tx_numeric_reuse=stats()
    def test_guard(self):
        with patch.dict('os.environ',{'GPU_AV1_TX_NUMERIC_REUSE':'1'}),self.assertRaisesRegex(RuntimeError,'TX numeric reuse'):execute(None,None,self.n,None)
if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--native',required=True,type=Path);LIB=p.parse_args().native;unittest.main(argv=[sys.argv[0]],verbosity=2)
