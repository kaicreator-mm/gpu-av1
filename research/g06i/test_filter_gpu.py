"""A04 exact host math and actual adaptive CUDA filter dispatch protocol."""
import argparse,ctypes as C,json,os,random,sys,unittest
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,need,sha
from test_cdef import G,fixture,PARAMS
from test_restoration import YUV
from test_hw_r2_integration import BASE,IntegratedEmulator
from test_fractional_batch_units import FakeDevice
from test_codec_dispatch import decode
import adaptive_gpu as gpu

# All pointers refer to owned full allocations; preserve outputs across chunks.
POINTERS={"deblock":2,"cdef":3,"wiener_h":2,"wiener_tile":4,"copy_chroma":2,"sgr_tile":3}
class Emu(IntegratedEmulator):
    lib=None
    def invoke(self,f,g,b,args,stream):
        if not f.startswith("filter_"):return super().invoke(f,g,b,args,stream)
        FakeDevice.invoke(self,f,g,b,args,stream)
        assert b==128 and 1<=g<=1024
        if self.broken=="filter":raise RuntimeError("injected filter failure")
        name=f[7:];ptrs=POINTERS[name];call=[];buffers={}
        for i,v in enumerate(args):
            if i<ptrs:
                p=v.value;assert p in self.buffers
                if p not in buffers:
                    old=self.content.get(p,b"")
                    buf=bytearray(self.buffers[p]);buf[:len(old)]=old;buffers[p]=buf
                call.append((C.c_ubyte*len(buffers[p])).from_buffer(buffers[p]))
            else:call.append(C.c_int(v.value))
        fn=getattr(self.lib,"host_"+name);fn.restype=None;fn(*call,C.c_int(g))
        for p,v in buffers.items():self.content[p]=bytes(v)

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n=NativeCPU(NATIVE,(192,256),qindex=160)
        Emu.lib=C.CDLL(str(MATH.resolve()));Emu.native=cls.n;Emu.broken=None
    def setUp(self):
        self.env=patch.dict(os.environ,dict(BASE,GPU_AV1_EXPERIMENTAL_LOOP_FILTERS="1"));self.env.start();self.addCleanup(self.env.stop)
        self.dev=patch.object(gpu,"Device",Emu);self.dev.start();self.addCleanup(self.dev.stop)
        self.g=self.n.geometry;self.raw=fixture(self.g)
    def session(self):
        s=gpu.AdaptiveGPU(b"fake",self.n);s.begin_frame(0,True,None);return s
    def done(self,s):
        s.publish_frame(0,self.raw);r=s.close();self.assertTrue(r["context_destroyed"]);return r
    def test_deblock_maps(self):
        s=self.session();w,h=self.g;c=w//64*(h//64)
        # Smooth discontinuities exercise wide and narrow taps.
        raw=bytes(110+4*((x//16+y//16)%3)+(x%5==0) for y in range(h) for x in range(w))+self.raw[w*h:]
        for split,tx,grid in ((None,None,None),([i%2==0 for i in range(c)],None,None),([False]*c,[i%2==0 for i in range(c)],None),([False]*c,None,[16]*(w//16*(h//16))),([False]*c,None,[32]*(w//16*(h//16)))):
            for lvl,ch,sh in ((32,24,2),(63,63,0),(0,0,0)):
                args=(raw,self.g,split,lvl,ch,sh,tx,grid)
                self.assertEqual(s.deblock(*args),self.n.deblock(*args))
        self.assertEqual(self.done(s)["loop_filters"]["calls"]["deblock"],15)
    def test_cdef(self):
        s=self.session();w,h=self.g;count=w//32*(h//32)
        for skip in ([False]*count,[True]*count,[i%3==0 for i in range(count)]):
            for params in ((3,0,0,0,0),(4,8,2,6,1),(6,15,4,15,4),(3,0,4,0,2)):
                self.assertEqual(s.cdef(self.raw,self.g,skip,params),self.n.cdef(self.raw,self.g,skip,params))
        self.done(s)
    def test_restoration(self):
        s=self.session();pre=bytes(v^31 for v in self.raw)
        for tap in (1,8,46,(2,-6,12,3,-7,15),(-5,8,-17,10,-23,46),YUV):
            self.assertEqual(s.restoration(self.raw,self.g,tap,pre),self.n.restoration(self.raw,self.g,tap,pre))
        self.done(s)
    def test_sgr_all_sets(self):
        s=self.session();pre=bytes(v^63 for v in self.raw)
        for ep in range(16):
            tap=("sgr",ep,0 if 10<=ep<=13 else -32,95 if ep>=14 else 31)
            self.assertEqual(s.restoration(self.raw,self.g,tap,pre),self.n.restoration(self.raw,self.g,tap,pre),str(tap))
        self.done(s)
    def test_failure_and_guard(self):
        s=self.session();Emu.broken="filter"
        try:
            with self.assertRaisesRegex(RuntimeError,"injected filter failure"):s.restoration(self.raw,self.g,8)
            with self.assertRaises(RuntimeError):s.publish_frame(0,self.raw)
            with self.assertRaises(RuntimeError):s.close()
            self.assertTrue(s.d.context_destroyed)
        finally:Emu.broken=None
        s=self.session()
        with self.assertRaises(RuntimeError):s.deblock(self.raw,self.g,None,32,24,2,tx_grid=[16])
        self.assertEqual(s.filters.launches,0)
        with self.assertRaises(RuntimeError):s.close()

def smoke(lib,math,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False);Emu.lib=C.CDLL(str(math.resolve()))
    raw=fixture(G)*2;runs=[]
    # One full fixed YUV Wiener and one SGR configuration, both actual codec.
    for label,tap in (("wiener",YUV),("sgr",("sgr",0,-32,31))):
        expected=None
        for mode in ("cpu","filter"):
            n=NativeCPU(lib,G,max_frames=8,qindex=160);isgpu=mode=="filter";Emu.native=n;Emu.broken=None
            flags=dict(BASE,GPU_AV1_EXPERIMENTAL_LOOP_FILTERS=str(int(isgpu)),GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS="1",
                GPU_AV1_EXPERIMENTAL_FRONTIER=str(int(isgpu)),GPU_AV1_EXPERIMENTAL_CHILD_WAVES=str(int(isgpu)),
                GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE=str(int(isgpu)),GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY=str(int(isgpu)))
            with patch.dict(os.environ,flags),patch.object(gpu,"Device",Emu):
                v,y,l,m=execute(raw,(0,),n,motion,b"fake" if isgpu else None,gpu_adaptive=isgpu,
                    adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,
                    deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS,restoration=tap)
            if expected is None:expected=(v,y,l)
            need(expected==(v,y,l),"filter codec parity")
            if isgpu:
                d=m["device"];f=d["loop_filters"]
                need(f["calls"]=={"deblock":2,"cdef":2,"restoration":2},"actual filter calls")
                need(d["launches"]==d["buffer_transaction"]["completed"]+f["launches"] and d["context_destroyed"] and d["frame_epoch"]["published"]==2,"filter completion")
                for name in f["calls"]:need(m["codec_operations"]["counts"]["av1.filter."+name+":cuda.filter"]==2,"registered GPU filter")
            runs.append(dict(label=label,mode=mode,bytes=len(v),metrics=m,ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode())))
            print("RUN",label,mode,len(v),m["device"]["loop_filters"] if isgpu else None,flush=True)
        decode(out,label,v,y,bin_dir)
    (out/"report.json").write_text(json.dumps(dict(physical_cuda=False,geometry=G,frames=2,qindex=160,runs=runs,dual_decoder_exact=True),indent=2,sort_keys=True)+"\n")
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for name in ("native","math","motion"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path);a=p.parse_args()
    if a.out:smoke(a.native,a.math,a.motion,a.out,a.bin_dir)
    else:NATIVE=a.native;MATH=a.math;unittest.main(argv=[sys.argv[0]],verbosity=2)
