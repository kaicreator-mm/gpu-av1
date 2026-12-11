import unittest
from unittest.mock import patch
from test_byte_pixels import ap
from test_gpu_av1_file_cli import FileTests
from gpu_av1_cli import read_config

class LeafReuse(unittest.TestCase):
    def test_snapshot_exact(self):
        g=(1920,1088);w,h=g
        src=[bytes(range(256))*(w*h//256),bytes(range(255,-1,-1))*(w*h//4//256),bytes(range(256))*(w*h//4//256)]
        for x,y,size in ((0,0,64),(2,2,64),(3,3,32),(58,32,64)):
            t=ap.Trial([bytearray(len(s)) for s in src],{},g,x//2,y//2,1,visible_height=1080)
            with patch.object(t,'coeff_profile',wraps=t.coeff_profile) as calls:
                v=ap.leaf_plane_snapshot(t,src,x,y,size,True)
                self.assertEqual(calls.call_count,3)
            for p,(data,prof) in enumerate(v):
                n=size if not p else size//2;pw=w if not p else w//2;px=x*(32 if not p else 16);py=y*(32 if not p else 16)
                self.assertEqual(data,bytes(z for j in range(n) for z in src[p][(py+j)*pw+px:(py+j)*pw+px+n]))
                self.assertEqual(prof,t.coeff_profile(p,x,y,size,True))
            self.assertFalse(t.local);self.assertFalse(t.rows);self.assertEqual(t.sse,0)
class Manifest(FileTests):
    def test_leaf_requires_motion(self):
        self.c.update(gop=120,route='rolling-motion',batch_score=True,resident_score=True,byte_pixels=True,leaf_reuse=True)
        with self.assertRaisesRegex(ValueError,'leaf reuse scope'):read_config(self.manifest,self.write())
        self.c['motion_trials']=True
        self.assertIs(read_config(self.manifest,self.write())['leaf_reuse'],True)
