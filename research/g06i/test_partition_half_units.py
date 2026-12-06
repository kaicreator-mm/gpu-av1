"""Mixed-size half-pel motion syntax, native interpolation and search."""
import argparse,sys,unittest
from pathlib import Path
from encode_cli import NativeCPU,execute
from test_partition_motion import G,source,shifted
from subpel import partition_scalar,partition_params,refine_partition
import adaptive_partition as ap
import partition_mv as pm
import mv_contract as mv
import ac_wire as ac
from check_wire import Ent
class Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n=NativeCPU(LIB,G,max_frames=8)
        cls.ref=source(G)
    def test_prediction(self):
        for size in (32,64):
            for x,y,v in ((0,0,(4,12)),(4,4,(-12,4)),(4,4,(8,-8)),(4,4,(0,0)),(18,10,(-4,-12))):
                for p in range(3):
                    self.assertEqual(self.n.predict_partition(self.ref,G,p,x,y,size,v),partition_scalar(self.ref,G,p,x,y,size,v))
    def test_motion_syntax(self):
        for radius in (16,32):
            for d in range(-radius*8,radius*8+1,4):
                for v in ((d,4),(4,d)):
                    for pred in ((0,0),(-4,8)):
                        info=dict(new_ctx=2,num=2,drl=[0],pred=pred)
                        rows=[]
                        for r in pm.symbols(info,v,radius,True):
                            ap.add(rows,r["field"],r["value"],r["cdf"],0,0,0)
                        b,_=ac.entropy(rows,G,partition=True,partition_motion=True)
                        # ac.entropy emits OBU, not bare tile.
                        from check_wire import obu
                        e=Ent(obu(b)[0][1])
                        self.assertEqual(pm.read(e,info,radius,True),v)
                        e.end()
    def test_refine(self):
        for size in (32,64):
            x=y=4;v=(4,-4);raw=bytearray(self.ref)
            for p in range(3):
                off,w,_,px,py,n,_,_=partition_params(G,p,x,y,size,v)
                a=partition_scalar(self.ref,G,p,x,y,size,v)
                for j in range(n):raw[off+(py+j)*w+px:off+(py+j)*w+px+n]=bytes(a[j*n:(j+1)*n])
            self.assertEqual(refine_partition(self.n,bytes(raw),self.ref,G,x,y,size,(16,-16),16),v)
    def test_refine_prediction_reuse(self):
        from unittest.mock import patch
        for size in (32,64):
            x=y=4;v=(4,-4);raw=bytearray(self.ref)
            for p in range(3):
                off,w,_,px,py,n,_,_=partition_params(G,p,x,y,size,v)
                a=partition_scalar(self.ref,G,p,x,y,size,v)
                for j in range(n):raw[off+(py+j)*w+px:off+(py+j)*w+px+n]=bytes(a[j*n:(j+1)*n])
            with patch.object(self.n,'predict_partition',wraps=self.n.predict_partition) as calls:
                ref=refine_partition(self.n,bytes(raw),self.ref,G,x,y,size,(8,-8),16)
                count=calls.call_count;calls.reset_mock();cache={}
                got=refine_partition(self.n,bytes(raw),self.ref,G,x,y,size,(8,-8),16,predictions=cache)
                self.assertEqual(got,ref);self.assertEqual(got,v);self.assertEqual(calls.call_count,count)
                self.assertLessEqual(len(cache),2);self.assertIn(got,cache)
                for key,planes in cache.items():
                    for p,plane in enumerate(planes):self.assertEqual(plane,bytes(partition_scalar(self.ref,G,p,x,y,size,key)))
    def test_motion_sse_portfolio(self):
        z=(0,0);a=(16,-16);b=(4,-4)
        self.assertEqual(ap.motion_sse_portfolio([z,z],{}),[z])
        self.assertEqual(ap.motion_sse_portfolio([z,a,b],{a:100,b:90}),[z,b])
        self.assertEqual(ap.motion_sse_portfolio([z,a,b],{a:90,b:100}),[z,a])
        self.assertEqual(ap.motion_sse_portfolio([z,a,b],{a:90,b:90}),[z,b])
        self.assertEqual(ap.motion_sse_portfolio([z,a,a],{a:1}),[z,a])
        with self.assertRaises(RuntimeError):ap.motion_sse_portfolio([z,a],{})
    def test_motion_sse_scores(self):
        for size in (32,64):
            x=y=4;v=(4,-4);seed=(16,-16);raw=bytearray(self.ref)
            for p in range(3):
                off,w,_,px,py,n,_,_=partition_params(G,p,x,y,size,v)
                a=partition_scalar(self.ref,G,p,x,y,size,v)
                for j in range(n):raw[off+(py+j)*w+px:off+(py+j)*w+px+n]=bytes(a[j*n:(j+1)*n])
            scores={};cache={}
            got=refine_partition(self.n,bytes(raw),self.ref,G,x,y,size,seed,16,predictions=cache,candidate_scores=scores)
            self.assertEqual(got,v);self.assertEqual(scores[got],0);self.assertEqual(set(scores),{seed,got})
            self.assertGreater(scores[seed],0)
            self.assertEqual(ap.motion_sse_portfolio([(0,0),seed,got],scores),[(0,0),v])
    def test_motion_sse_guard(self):
        from unittest.mock import patch
        with patch.dict('os.environ',{'GPU_AV1_MOTION_SEARCH':'sse-best'}),self.assertRaisesRegex(RuntimeError,'motion search'):execute(None,None,self.n,None)
    def test_native_visible_prediction(self):
        g=(1920,1088);n=NativeCPU(LIB,g,max_frames=4,qindex=208)
        # Poison internal padded rows; actual predictor must clamp at 1080/540.
        planes=[]
        for scale in (1,2,2):
            w,h=g[0]//scale,g[1]//scale;vh=1080//scale
            planes.append(b"".join(bytes([(j*17+31)%256])*w for j in range(vh))+bytes([251])*w*(h-vh))
        ref=b"".join(planes);v=(188,4);x,y,size=2,31,64
        self.assertTrue(pm.native_candidate(v,x,y,size,g,32,1080,True))
        self.assertFalse(pm.native_candidate((196,4),x,y,size,g,32,1080,True))
        self.assertFalse(pm.native_candidate((0,4),2,32,64,g,32,1080,True))
        for p in range(3):
            got=n.predict_partition(ref,g,p,x,y,size,v,1080)
            self.assertEqual(got,partition_scalar(ref,g,p,x,y,size,v,1080))
            self.assertNotEqual(got,partition_scalar(ref,g,p,x,y,size,v))
        with self.assertRaises(RuntimeError):n.predict_partition(ref,g,0,x,y,size,(196,4),1080)
        with self.assertRaises(RuntimeError):n.predict_partition(ref,g,0,2,32,64,(0,4),1080)
    def test_native_refine_rejects_padding_seed(self):
        from unittest.mock import patch
        g=(1920,1088);n=NativeCPU(LIB,g,max_frames=4,qindex=208)
        ref=bytes([128])*(g[0]*g[1]*3//2);x,y,size=2,31,64;seen=[]
        actual=n.predict_partition
        def pred(r,geom,p,a,b,s,v,visible_height=None):
            self.assertEqual(visible_height,1080)
            self.assertTrue(pm.native_candidate(v,a,b,s,geom,32,1080,True));seen.append(v)
            return actual(r,geom,p,a,b,s,v,visible_height)
        with patch.object(n,'predict_partition',side_effect=pred):
            v=refine_partition(n,ref,ref,g,x,y,size,(256,0),32,1080)
        self.assertTrue(seen);self.assertEqual(v,(0,0));self.assertNotIn((256,0),seen)
    def test_domains(self):
        self.assertTrue(pm.legal((4,4),0,0,32,G,16,True))
        self.assertFalse(pm.legal((4,4),0,0,32,G,16))
        self.assertFalse(pm.legal((-4,0),0,0,32,G,16,True))
        with self.assertRaises(RuntimeError):self.n.predict_partition(self.ref,G,0,0,0,32,(-4,0))
        with self.assertRaises(RuntimeError):execute(None,None,None,None,adaptive_inter=True,half=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",required=True,type=Path)
    LIB=p.parse_args().native;unittest.main(argv=[sys.argv[0]],verbosity=2)
