"""A03 shared arithmetic + actual codec scheduling, host only."""
import argparse,ctypes as C,json,random,os,sys,unittest,struct
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,need,sha
from test_cdef import G,fixture
from test_hw_r2_integration import changing_frames,BASE
from test_codec_dispatch import decode
from test_fractional_batch_units import FakeDevice,vectors
from batch_provider import BatchMotion
import resident_motion

def load(path):
    lib=C.CDLL(str(path.resolve()))
    f=lib.motion_special_host
    f.argtypes=[C.c_void_p,C.c_void_p,C.c_int,C.c_int,C.c_int,C.POINTER(C.c_int64)];f.restype=C.c_int
    g=lib.prediction_special_host
    g.argtypes=[C.c_void_p]+[C.c_int]*7+[C.c_void_p,C.c_int];g.restype=C.c_int
    # seven integer arguments: w,h,n,x,y,dx,dy
    return lib
def search(fn,src,ref,w,h,r):
    out=(C.c_int64*(w//64*(h//64)*6))()
    need(fn(src,ref,w,h,r,out)==0,"search");return bytes(out)
def ref_search(lib,r):
    f=getattr(lib,"search_top2" if r==16 else "search_hier32")
    f.argtypes=[C.c_void_p,C.c_void_p,C.c_int,C.c_int,C.c_int,C.POINTER(C.c_int64)];f.restype=C.c_int
    return f
class Emu(FakeDevice):
    lib=None
    def __init__(self,cubin):
        super().__init__(cubin);self.hardware_profile["warp_size"]=32
    def invoke(self,f,g,b,args,stream):
        super().invoke(f,g,b,args,stream)
        if f in ("score_warp","coarse32_warp"):
            a,z,_,w,h,r=[v.value for v in args];assert b==128
            self.pair=(a,z,w,h,r)
        elif f in ("reduce_warp","coarse_reduce32_warp"):
            assert b==32
            _,out,r=[v.value for v in args]
            a,z,w,h,r=self.pair
            self.content[out]=search(self.lib.motion_special_host,self.content[a],self.content[z],w,h,r)
        elif f=="fine32_warp":
            # Host comparator already computes the identical fine phase.
            assert b==128
        elif f=="predict_fractional_small":
            ref,vec,out,w,h,visible,first=[a.value for a in args]
            raw=self.content[ref];mvs=struct.unpack("<"+"i"*(w//64*(h//64)*2),self.content[vec])
            result=bytearray(g*4096)
            for lane in range(g):
                sb=first+lane//6;p=lane%3;mode=lane//3%2;s=2 if p else 1;n=64//s
                pw=w//s;ph=visible//s;off=0 if p==0 else w*h+(p-1)*w*h//4
                x=sb%(w//64)*n;y=sb//(w//64)*n
                dy,dx=(mvs[sb*2]*2//s,mvs[sb*2+1]*2//s) if mode else (0,0)
                buf=C.create_string_buffer(n*n)
                need(self.lib.prediction_special_host(raw[off:],pw,ph,n,x,y,dx,dy,buf,1)==0,"prediction")
                result[lane*4096:lane*4096+n*n]=buf.raw
            self.content[out]=bytes(result)
class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lib=load(SPECIAL);cls.ref=C.CDLL(str(MOTION.resolve()));Emu.lib=cls.lib
        cls.native=NativeCPU(NATIVE,G,qindex=160)
    def test_search_exact(self):
        w,h=192,256;rng=random.Random(84);size=w*h*3//2
        a=bytes(rng.randrange(256) for _ in range(size))
        for src,ref in ((a,a),(a,bytes(v^255 for v in a)),(bytes(size),bytes(size)),(bytes(size),bytes([255])*size)):
            for r in (16,32):
                self.assertEqual(search(self.lib.motion_special_host,src,ref,w,h,r),search(ref_search(self.ref,r),src,ref,w,h,r))
    def test_all_interpolation_phases(self):
        rng=random.Random(117)
        for n in (32,64):
            w,h=2*n,2*n
            raw=bytes(rng.randrange(256) for _ in range(w*h))
            for x,y in ((0,0),(w-n,h-n)):
                for fx in range(16):
                    for fy in range(16):
                        dx=fx-16;dy=fy-16
                        a=C.create_string_buffer(n*n);b=C.create_string_buffer(n*n)
                        for small,out in ((0,a),(1,b)):
                            self.assertEqual(self.lib.prediction_special_host(raw,w,h,n,x,y,dx,dy,out,small),0)
                        self.assertEqual(a.raw,b.raw)
    def test_managed_prediction(self):
        raw=fixture(G)
        with patch.object(resident_motion,"Device",Emu),patch.dict(os.environ,{"GPU_AV1_EXPERIMENTAL_MOTION_WARP":"1","GPU_AV1_EXPERIMENTAL_PRED_SMALL":"1"}):
            m=BatchMotion(b"fake",G,self.native,1,half=True)
            m.begin_codec_frame(0,True,None);m.publish_codec_frame(0,raw);m.begin_codec_frame(1,False,raw)
            m(raw,raw,G);m.prepare(vectors())
            self.assertEqual(m.prediction(0,0,0,64),b"".join(raw[j*G[0]:j*G[0]+64] for j in range(64)))
            self.assertEqual(sum(x[0]=="predict_fractional_small" for x in m.d.invocations),2)
            m.publish_codec_frame(1,raw);r=m.close()
            self.assertEqual((r["motion_variant"],r["prediction_variant"]),("warp","small"))
    def test_capability_guard(self):
        with patch.object(resident_motion,"Device",FakeDevice),patch.dict(os.environ,{"GPU_AV1_EXPERIMENTAL_MOTION_WARP":"1"}):
            with self.assertRaises(RuntimeError):resident_motion.ResidentMotion(b"fake",G,1)
def smoke(native,special,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False);Emu.lib=load(special)
    raw=changing_frames();runs=[]
    for r in (16,32):
        expected=None
        for mode in ("cpu","warp"):
            n=NativeCPU(native,G,max_frames=8,qindex=176);gpu=mode=="warp"
            with patch.dict(os.environ,dict(BASE,GPU_AV1_EXPERIMENTAL_MOTION_WARP=str(int(gpu)),GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS="1")),patch.object(resident_motion,"Device",Emu):
                v,y,l,m=execute(raw,(0,2),n,motion,b"fake" if gpu else None,radius=r,rd_zero=True)
            if expected is None:expected=(v,y,l)
            need(expected==(v,y,l),"codec parity")
            if gpu:
                need(m["device"]["reference_residency"]["consumed_pairs"]==2 and m["device"]["motion_variant"]=="warp","managed motion")
                need(m["device"]["launches"]==(6 if r==32 else 4),"launch parity")
            runs.append(dict(radius=r,mode=mode,metrics=m,ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode())))
            print("RUN",r,mode,len(v),flush=True)
        decode(out,"motion-"+str(r),v,y,bin_dir)
    (out/"report.json").write_text(json.dumps(dict(physical_cuda=False,frames=4,keys=[0,2],geometry=G,qindex=176,runs=runs,dual_decoder_exact=True),indent=2,sort_keys=True)+"\n")
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for n in ("native","special","motion"):p.add_argument("--"+n,type=Path,required=True)
    p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.out:smoke(a.native,a.special,a.motion,a.out,a.bin_dir)
    else:NATIVE=a.native;SPECIAL=a.special;MOTION=a.motion;unittest.main(argv=[sys.argv[0]],verbosity=2)
