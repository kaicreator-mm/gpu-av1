#!/usr/bin/env python3
"""Focused unit tests only; no whole-video or V100 acceptance."""
import argparse,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU,execute
from codec_aligned import edge_pad
from rate_control import RateControl
from subpel import scalar,refine,plane_params,TAPS
import mv_contract as mv
from test_contract import decode_component
G=(640,384)
class SubpelTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.native=NativeCPU(LIB,G,max_frames=8)
        cls.ref=bytes((i*17+(i//640)*7+(i//13)*3)%256 for i in range(640*384*3//2))
    def test_filter_sum(self):
        self.assertTrue(all(sum(t)==128 for t in TAPS))
        self.assertEqual(TAPS[0],(0,0,0,128,0,0,0,0))
    def test_components(self):
        for radius in (16,32):
            for d in range(-16*radius,16*radius+1,4):
                if d:
                    for axis in (0,1):
                        rows=mv.component(d,axis,radius,half=True)
                        self.assertEqual(decode_component(rows),d)
                        self.assertEqual(rows[-1]["value"],((abs(d)-1)>>1)&3)
        with self.assertRaises(ValueError):mv.component(4,0)
    def test_native_scalar(self):
        for bx,by,vec in ((0,0,(4,4)),(2,2,(-4,12)),(2,2,(12,-4)),
                          (2,2,(8,8)),(2,2,(0,0)),(2,2,(-16,16)),(9,5,(-4,-4))):
            for p in range(3):
                expected=scalar(self.ref,G,p,bx,by,vec)
                self.assertEqual(self.native.predict_subpel(self.ref,G,p,bx,by,vec),expected)
    def test_integer_copy(self):
        for p in range(3):
            off,w,_,x,y,n,dx,dy=plane_params(G,p,2,2,(-16,16))
            a=off+(y+dy//16)*w+x+dx//16
            exact=[v for j in range(n) for v in self.ref[a+j*w:a+j*w+n]]
            self.assertEqual(self.native.predict_subpel(self.ref,G,p,2,2,(-16,16)),exact)
    def test_flat_and_boundary(self):
        ref=bytes([117])*len(self.ref)
        for p in range(3):
            n=64 if not p else 32
            self.assertEqual(self.native.predict_subpel(ref,G,p,0,0,(4,4)),[117]*(n*n))
        with self.assertRaises(RuntimeError):self.native.predict_subpel(ref,G,0,0,0,(-4,4))
        with self.assertRaises(RuntimeError):self.native.predict_subpel(ref,G,0,0,0,(4,4),1080)
    def test_native1080_edge(self):
        geom=(1920,1088)
        n=NativeCPU(LIB,geom)
        visible=bytes((i*7+i//1920*9)%256 for i in range(1920*1080*3//2))
        ref=edge_pad(visible,(1920,1080))
        for p in range(3):
            self.assertEqual(n.predict_subpel(ref,geom,p,29,16,(-4,-4),1080),
                scalar(ref,geom,p,29,16,(-4,-4),1080))
    def test_refinement(self):
        bx=by=2;truth=(4,4);raw=bytearray(self.ref)
        for p in range(3):
            off,w,_,x,y,n,_,_=plane_params(G,p,bx,by,truth)
            pred=scalar(self.ref,G,p,bx,by,truth)
            for j in range(n):raw[off+(y+j)*w+x:off+(y+j)*w+x+n]=bytes(pred[j*n:(j+1)*n])
        self.assertEqual(refine(self.native,bytes(raw),self.ref,G,bx,by,(16,16),16),truth)
    def test_stack(self):
        prefix={(0,0):("NEWMV",(4,4))}
        info=mv.stack(prefix,1,0,G,half=True)
        self.assertEqual(info["pred"],(4,4))
        self.assertEqual([(r["field"],r["value"]) for r in mv.mode_symbols(info,(4,4))],[("new_mv",0),("mv_joint",0)])
    def test_unsupported_backend(self):
        with self.assertRaisesRegex(RuntimeError,"compiled GPU backend"):
            execute(None,None,None,None,batch=True,half=True)
    def test_rate_controller(self):
        rc=RateControl(10000,128)
        self.assertEqual(rc.update(3000,3)["next_qindex"],144)
        self.assertEqual(rc.update(100,3)["next_qindex"],128)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True)
    a=p.parse_args();LIB=a.native
    unittest.main(argv=[sys.argv[0]],verbosity=2)
