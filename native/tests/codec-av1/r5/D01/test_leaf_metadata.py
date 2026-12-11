import unittest,random
from unittest.mock import patch
from types import SimpleNamespace
from test_byte_pixels import ap
from test_gpu_av1_file_cli import FileTests
from gpu_av1_cli import read_config
from persistent_handoff import verify_leaf_metadata

class Metadata(unittest.TestCase):
    def test_sparse_prefix_choices(self):
        rng=random.Random(71)
        native=SimpleNamespace(byte_sse=lambda n,a,b:sum((x-y)**2 for x,y in zip(a,b)),sse=lambda n,a,b:0,d01_leaf_metadata=None)
        stats=dict(prefix_checks=0,dense_positions_avoided=0)
        for n in (16,32,64):
            scan=ap.ac.scan_for(n);count=min(n,32)**2
            for i in range(60):
                anchor=[0]*count;anchor[0]=rng.randint(-2,2)
                v=anchor.copy();v[scan[rng.randrange(1,16)]]=rng.randint(-2,2)
                src=bytes(n*n);base=dict(ordinal=0,status='OK',recon=src,sse=4)
                a=dict(src=src,prediction=src,n=n,p=0,x=0,y=0,index=0,ordinal=0,prof={},rd_zero=True,anchor=anchor,base=base,vectors=[v],err=4,q=anchor[0],scan=scan,count=count)
                with patch.dict(ap.finish_candidates.__globals__,{'tx_rows':lambda *a: ([],(0,0)),'rate':lambda _:0.0}):
                    native.d01_leaf_metadata=None;old=ap.finish_candidates(native,a,[dict(base,sse=2)])
                    native.d01_leaf_metadata=stats;new=ap.finish_candidates(native,a,[dict(base,sse=2)])
                self.assertEqual(old,new)
        self.assertEqual(stats['prefix_checks'],360)
    def test_receipt(self):
        v=dict(predictions=9,pixel_predictions=9,selected_predictions=3,selected_hashes=3,prefix_checks=9,dense_positions_avoided=9*1008)
        l=dict(plane_consumers=9,snapshots=3)
        verify_leaf_metadata(v,l)
        v['selected_hashes']=0
        with self.assertRaises(ValueError):verify_leaf_metadata(v,l)
class Manifest(FileTests):
    def test_scope(self):
        self.c.update(gop=120,route='rolling-motion',batch_score=True,resident_score=True,byte_pixels=True,motion_trials=True,leaf_reuse=True,leaf_metadata=True)
        with self.assertRaisesRegex(ValueError,'leaf metadata scope'):read_config(self.manifest,self.write())
        self.c['anchor_reuse']=True
        self.assertIs(read_config(self.manifest,self.write())['leaf_metadata'],True)
