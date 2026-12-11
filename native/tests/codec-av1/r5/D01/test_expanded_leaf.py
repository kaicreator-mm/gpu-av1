import unittest,os
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch
from expanded_leaf import leaf_scope,verify_leaf
from expanded_residual import expanded_scope
class Leaf(unittest.TestCase):
    def test_receipt_and_restore(self):
        n=SimpleNamespace(qindex=8,frontier_enabled=True,motion_trials=True)
        with leaf_scope(n,True) as r:
            n.d01_leaf_reuse.update(leaves=1,snapshots=3,plane_consumers=9,avoided_extractions=6,header_reuses=3)
            n.d01_leaf_metadata.update(predictions=9,pixel_predictions=9,selected_predictions=3,selected_hashes=3,prefix_checks=9,dense_positions_avoided=9*992)
        self.assertEqual(r['hashes_avoided'],6);self.assertFalse(hasattr(n,'d01_byte_pixels'))
        with self.assertRaises(ValueError):verify_leaf(r['leaf_reuse'],dict(r['metadata'],dense_positions_avoided=0))
        n.qindex=32
        with self.assertRaises(ValueError):
            with leaf_scope(n,True):pass
    def test_expanded_prefix_choices(self):
        import encode_cli
        from encode_cli import NativeCPU
        from codec_aligned import codec
        from rolling_refs import selected_header
        from wide_quantizer import adapter,private_module
        from wide_reference import INTERNAL
        from random import Random
        root=Path(__file__).parent
        ap=private_module(SimpleNamespace(__file__=str(root/'research/g06f/f01/adaptive_partition.py')),'expanded_leaf_test')
        Native,_,_,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
        n=Native(Path(os.environ['D01_NATIVE']),INTERNAL,max_frames=4,qindex=8,lane_cpu=3)
        rng=Random(53)
        with expanded_scope(n,encoder,Path(os.environ['D01_SPEC']),Path(os.environ['D01_PROJECTION']),32,255,inter=True):
            a=encoder.__globals__;ac=a['ac'];stats=dict(prefix_checks=0,dense_positions_avoided=0)
            for size in (16,32,64):
                scan=ac.scan_for(size);count=min(size,32)**2
                for j in range(20):
                    v=[0]*count;v[scan[31]]=rng.choice((-255,255))
                    anchor=[0]*count;src=bytes(size*size)
                    base=dict(ordinal=0,status='OK',recon=src,sse=4)
                    p=dict(src=src,prediction=src,n=size,p=0,x=0,y=0,index=0,ordinal=0,prof={},rd_zero=True,anchor=anchor,base=base,vectors=[v],err=4,q=0,scan=scan,count=count)
                    with patch.dict(a,{'tx_rows':lambda *a:([],(0,0)),'rate':lambda _:0.0}):
                        n.d01_leaf_metadata=None;old=a['finish_candidates'](n,p,[dict(base,sse=2)])
                        n.d01_leaf_metadata=stats;new=a['finish_candidates'](n,p,[dict(base,sse=2)])
                    self.assertEqual(old,new)
            self.assertEqual(stats['prefix_checks'],120)
