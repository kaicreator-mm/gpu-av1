"""Existing operation consumers and managed motion reference lifecycle."""
import argparse,ctypes as C,json,os,subprocess,sys,unittest
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,need,sha
from codec_dispatch import CodecDispatch,CodecNative
from test_adaptive_gpu import descriptor
from test_cdef import G,fixture,PARAMS
from test_hw_r2_integration import BASE,changing_frames,IntegratedEmulator
from test_fractional_batch_units import FakeDevice,vectors
from batch_provider import BatchMotion
import resident_motion,adaptive_gpu

class MotionEmulator(FakeDevice):
    """Wire consumer using actual native motion search, not CUDA arithmetic."""
    library=None
    def invoke(self,f,g,b,args,stream):
        super().invoke(f,g,b,args,stream)
        if f in ("score","coarse32"):
            a,ref,_,w,h,r=[v.value for v in args]
            self.pair=(a,ref,w,h,r)
        elif f in ("reduce","coarse_reduce32"):
            _,out,r=[v.value for v in args]
            a,ref,w,h,radius=self.pair
            assert r==radius and g==w//64*(h//64)
            fn=C.CDLL(str(self.library.resolve())).search_top2
            fn.argtypes=[C.c_void_p,C.c_void_p,C.c_int,C.c_int,C.c_int,C.POINTER(C.c_int64)];fn.restype=C.c_int
            v=(C.c_int64*(g*6))()
            assert fn(self.content[a],self.content[ref],w,h,r,v)==0
            self.content[out]=bytes(v)

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,G,qindex=160);MotionEmulator.library=MOTION
    def test_registered_native(self):
        n=self.n;r=CodecDispatch();w=CodecNative(n,r);a=descriptor(16,160,0)
        self.assertEqual(w.candidates([a]),n.candidates([a]))
        self.assertEqual(w.byte_sse(16,a["prediction"],a["prediction"]),0)
        raw=fixture(G)
        self.assertEqual(w.predict_subpel(raw,G,0,0,0,(0,0)),n.predict_subpel(raw,G,0,0,0,(0,0)))
        self.assertEqual(w.predict_partition(raw,G,0,0,0,32,(0,0)),n.predict_partition(raw,G,0,0,0,32,(0,0)))
        self.assertEqual(w.partition_search(raw,raw,0,0,32,16),n.partition_search(raw,raw,0,0,32,16))
        self.assertEqual(w.deblock(raw,G,None,32,24,2),n.deblock(raw,G,None,32,24,2))
        self.assertEqual(w.cdef(raw,G,[False]*240,PARAMS),n.cdef(raw,G,[False]*240,PARAMS))
        self.assertEqual(w.restoration(raw,G,8),n.restoration(raw,G,8))
        self.assertEqual(sum(r.report()["counts"].values()),8)
        # Actual AVX2 registry selection is explicit and checked at dispatch.
        if "avx2" in n.hw_profile.isa:
            a=NativeCPU(LIB,G,qindex=160,hardware_mode="avx2")
            self.assertEqual(CodecNative(a,r).byte_sse(16,bytes(256),bytes(256)),0)
            self.assertEqual(r.report()["counts"]["av1.distortion.byte_sse:cpu.avx2.byte_sse"],1)
    def test_dense_cuda_and_resource_admission(self):
        IntegratedEmulator.native=self.n;IntegratedEmulator.broken=None
        with patch.object(adaptive_gpu,"Device",IntegratedEmulator),patch.dict(os.environ,BASE):
            d=adaptive_gpu.AdaptiveGPU(b"fake",self.n);r=CodecDispatch();w=CodecNative(d,r,True)
            a=descriptor(32,160,0)
            self.assertEqual(w.candidates([a]),self.n.candidates([a]))
            self.assertEqual(r.report()["counts"]["av1.inverse.dense:cuda.inverse"],1)
            self.assertTrue(d.close()["context_destroyed"])
        with patch.object(resident_motion,"Device",MotionEmulator):
            d=resident_motion.ResidentMotion(b"fake",G,1);r=CodecDispatch()
            d.d.hardware_profile["max_threads_per_block"]=64
            with self.assertRaises(RuntimeError):r.call("motion_search","cuda.motion",d,fixture(G),fixture(G),G,owner=d)
            self.assertEqual(d.d.launches,0);self.assertTrue(r.failed)
            d.close()
    def test_operation_poison(self):
        r=CodecDispatch();w=CodecNative(self.n,r)
        with self.assertRaises(RuntimeError):w.byte_sse(16,b"bad",b"bad")
        with self.assertRaises(RuntimeError):w.candidates([descriptor(16,160,0)])
        with self.assertRaises(RuntimeError):r.report()
        with self.assertRaises(RuntimeError):CodecDispatch().call("byte_sse","cuda.unknown",lambda:0)
    def test_motion_epoch_and_consumption(self):
        raw=fixture(G);other=bytes(v^1 for v in raw)
        with patch.object(resident_motion,"Device",MotionEmulator):
            m=resident_motion.ResidentMotion(b"fake",G,2)
            m.begin_codec_frame(0,True,None);m.publish_codec_frame(0,raw)
            m.begin_codec_frame(1,False,raw);m(other,raw,G)
            self.assertEqual(m.resident_pair,(1,0))
            m.publish_codec_frame(1,other)
            m.begin_codec_frame(2,True,None);m.publish_codec_frame(2,raw)
            m.begin_codec_frame(3,False,raw);m(other,raw,G);m.publish_codec_frame(3,other)
            a=m.close()["reference_residency"]
            self.assertEqual((a["source_uploads"],a["reference_uploads"],a["consumed_pairs"]),(2,2,2))
            self.assertEqual(a["epoch"]["published"],4);self.assertTrue(a["retired"])
    def test_stale_reference_no_upload(self):
        raw=fixture(G)
        with patch.object(resident_motion,"Device",MotionEmulator):
            m=resident_motion.ResidentMotion(b"fake",G,1)
            m.begin_codec_frame(0,True,None);m.publish_codec_frame(0,raw)
            m.begin_codec_frame(1,False,raw)
            with self.assertRaises(RuntimeError):m(raw,bytes(v^1 for v in raw),G)
            self.assertEqual(m.d.uploads,[])
            with self.assertRaises(RuntimeError):m.close()
            self.assertTrue(m.d.context_destroyed)
    def test_managed_batch_reference_consumer(self):
        raw=fixture(G)
        with patch.object(resident_motion,"Device",MotionEmulator):
            m=BatchMotion(b"fake",G,self.n,1,half=True)
            m.begin_codec_frame(0,True,None);m.publish_codec_frame(0,raw)
            m.begin_codec_frame(1,False,raw);m(raw,raw,G)
            before=len(m.d.uploads)
            m.prepare(vectors())
            self.assertTrue(all(x[3][0]==m.ps[1].value for x in m.d.invocations if x[0]=="predict_fractional"))
            self.assertTrue(all(x[3][1]==m.ps[1].value for x in m.d.invocations if x[0] in ("propose","reconstruct")))
            self.assertFalse(any(p in (m.ps[0].value,m.ps[1].value) for p,n in m.d.uploads[before:]))
            self.assertEqual(len(m.prediction(0,0,0,64)),4096)
            m.publish_codec_frame(1,raw);self.assertIsNone(m.predictions)
            with self.assertRaises(RuntimeError):m.prediction(0,0,0,64)
            self.assertEqual(m.close()["reference_residency"]["consumed_pairs"],1)
    def test_pending_batch_blocks_publication(self):
        raw=fixture(G)
        with patch.object(resident_motion,"Device",MotionEmulator):
            m=BatchMotion(b"fake",G,self.n,1)
            m.begin_codec_frame(0,True,None);m.publish_codec_frame(0,raw)
            m.begin_codec_frame(1,False,raw);m(raw,raw,G)
            with self.assertRaises(RuntimeError):m.publish_codec_frame(1,raw)
            with self.assertRaises(RuntimeError):m.close()
            self.assertTrue(m.d.context_destroyed)

def decode(out,name,v,y,bin_dir):
    f=out/(name+".ivf");f.write_bytes(v)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        need(Path(str(f)+"."+suf).read_bytes()==y,"decoder "+exe)

def smoke(lib,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False);MotionEmulator.library=motion
    raw=changing_frames();keys=(0,2);runs=[]
    # Existing fixed motion path consumes the resident reference pair.
    for mode in ("cpu_reference","cuda_motion"):
        n=NativeCPU(lib,G,max_frames=8,qindex=176)
        isgpu=mode=="cuda_motion"
        with patch.dict(os.environ,dict(BASE,GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS="1" if isgpu else "0")),patch.object(resident_motion,"Device",MotionEmulator):
            v,y,l,m=execute(raw,keys,n,motion,b"fake" if isgpu else None,rd_zero=True)
        if not isgpu:expected=(v,y,l)
        else:
            need(expected==(v,y,l),"resident motion codec parity")
            res=m["device"]["reference_residency"]
            need(res["managed"] and res["epoch"]["published"]==4 and res["consumed_pairs"]==res["reference_uploads"]==2 and res["retired"],"managed reference lifecycle")
            need(m["codec_operations"]["counts"]["av1.motion.search:cuda.motion"]==2,"actual motion operation dispatch")
        runs.append(dict(mode=mode,metrics=m));print("RUN",mode,len(v),flush=True)
    decode(out,"motion",v,y,bin_dir)
    fixed=dict(ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),runs=runs,dual_decoder_exact=True)
    # Exercise current adaptive codec and exact source resident score path
    # together with all three existing loop filters.
    raw=fixture(G)*2;runs=[];expected=None
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS,restoration=8)
    for mode in ("cpu_reference","cuda_resident_operations"):
        n=NativeCPU(lib,G,max_frames=8,qindex=160)
        isgpu=mode!="cpu_reference"
        IntegratedEmulator.native=n;IntegratedEmulator.broken=None
        flags=dict(BASE,GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS=str(int(isgpu)),GPU_AV1_EXPERIMENTAL_FRONTIER=str(int(isgpu)),GPU_AV1_EXPERIMENTAL_CHILD_WAVES=str(int(isgpu)),GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE=str(int(isgpu)),GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY=str(int(isgpu)))
        with patch.dict(os.environ,flags),patch.object(adaptive_gpu,"Device",IntegratedEmulator):
            v,y,l,m=execute(raw,(0,),n,motion,b"fake" if isgpu else None,gpu_adaptive=isgpu,**opts)
        if expected is None:expected=(v,y,l)
        need(expected==(v,y,l),"adaptive operation parity")
        if isgpu:
            c=m["codec_operations"]["counts"]
            for k in ("av1.filter.deblock:cpu.native","av1.filter.cdef:cpu.native","av1.filter.restoration:cpu.native"):
                need(c[k]==2,"actual filter dispatch")
            need(m["device"]["context_destroyed"] and m["device"]["resident_source"]["uploads"]==2 and n.calls["native_ac"]==0,"resident score lifecycle")
        runs.append(dict(mode=mode,metrics=m));print("RUN",mode,len(v),flush=True)
    decode(out,"adaptive",v,y,bin_dir)
    adaptive=dict(ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),runs=runs,dual_decoder_exact=True)
    (out/"report.json").write_text(json.dumps(dict(physical_cuda=False,motion=fixed,adaptive=adaptive),indent=2,sort_keys=True)+"\n")
    print("PASS",json.dumps(dict(motion=fixed["runs"][1]["metrics"]["device"]["reference_residency"],adaptive=adaptive["runs"][1]["metrics"]["codec_operations"]["counts"])),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--motion",type=Path,required=True);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.out:smoke(a.native,a.motion,a.out,a.bin_dir)
    else:LIB=a.native;MOTION=a.motion;unittest.main(argv=[sys.argv[0]],verbosity=2)
