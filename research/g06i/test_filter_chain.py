"""A05 bounded fixed-filter chain with real shared-math consumer tests."""
import argparse,ctypes as C,json,os,sys,unittest
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,need,sha
from test_cdef import G,fixture,PARAMS
from test_restoration import YUV
from test_hw_r2_integration import BASE
from test_filter_gpu import Emu
from test_sparse_score import SmallEmulator,load_math
from test_codec_dispatch import decode
import adaptive_gpu as gpu

class Combined(Emu,SmallEmulator):
    pass

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n=NativeCPU(NATIVE,(192,256),qindex=160)
        Combined.native=cls.n;Combined.lib=C.CDLL(str(FILTER.resolve()));Combined.math=load_math(SMALL);Combined.broken=None
    def setUp(self):
        self.g=self.n.geometry;self.raw=fixture(self.g)
        p=patch.dict(os.environ,dict(BASE,GPU_AV1_EXPERIMENTAL_LOOP_FILTERS="1",GPU_AV1_EXPERIMENTAL_FILTER_CHAIN="1"));p.start();self.addCleanup(p.stop)
        p=patch.object(gpu,"Device",Combined);p.start();self.addCleanup(p.stop)
    def session(self):
        s=gpu.AdaptiveGPU(b"fake",self.n);s.begin_frame(0,True,None);return s
    def test_fixed_three_stages(self):
        s=self.session();raw=self.raw;g=self.g;skip=[False]*(g[0]//32*(g[1]//32))
        self.assertTrue(s.begin_filter_chain(0,raw,g,("deblock","cdef","restoration")))
        pre=s.deblock(raw,g,None,32,24,2);post=s.cdef(pre,g,skip,PARAMS);out=s.restoration(post,g,YUV,pre)
        self.assertEqual(out,self.n.restoration(self.n.cdef(self.n.deblock(raw,g,None,32,24,2),g,skip,PARAMS),g,YUV,pre))
        self.assertEqual(s.filters.reused_uploads,3)
        self.assertEqual(s.filters.download_bytes,3*len(raw))
        self.assertEqual(s.filters.waits,3)
        self.assertEqual(len(s.filters.chain["slots"]),3)
        s.finish_filter_chain(0,out);s.publish_frame(0,out);m=s.close()["loop_filters"]
        self.assertEqual(m["chain_frames"],1);self.assertFalse(m["chain_active"])
    def test_two_stages_noop_and_alias(self):
        for stages in (("deblock","restoration"),("cdef","restoration"),("deblock","cdef")):
            s=self.session();raw=self.raw;g=self.g;skip=[False]*(g[0]//32*(g[1]//32))
            s.begin_filter_chain(0,raw,g,stages);y=raw
            if "deblock" in stages:y=s.deblock(y,g,None,0,0,0)
            pre=y
            if "cdef" in stages:y=s.cdef(y,g,skip,(3,0,0,0,0))
            if "restoration" in stages:y=s.restoration(y,g,("sgr",0,-32,31),pre)
            self.assertEqual(y,self.n.restoration(raw,g,("sgr",0,-32,31),raw) if "restoration" in stages else raw)
            s.finish_filter_chain(0,y);s.publish_frame(0,y);s.close()
    def test_reject_identity_and_order(self):
        for bad in ("order","copy","pre","publish"):
            s=self.session();g=self.g;raw=self.raw;skip=[False]*(g[0]//32*(g[1]//32))
            s.begin_filter_chain(0,raw,g,("deblock","cdef","restoration"))
            with self.assertRaises(RuntimeError):
                if bad=="order":s.cdef(raw,g,skip,PARAMS)
                elif bad=="copy":s.deblock(bytes(bytearray(raw)),g,None,32,24,2)
                elif bad=="publish":s.publish_frame(0,raw)
                else:
                    pre=s.deblock(raw,g,None,32,24,2);post=s.cdef(pre,g,skip,PARAMS)
                    s.restoration(post,g,YUV,bytes(bytearray(pre)))
            with self.assertRaises(RuntimeError):s.close()
            self.assertTrue(s.d.context_destroyed)
    def test_final_publication_identity(self):
        s=self.session();g=self.g;raw=self.raw;skip=[False]*(g[0]//32*(g[1]//32))
        s.begin_filter_chain(0,raw,g,("deblock","cdef"))
        y=s.deblock(raw,g,None,32,24,2);y=s.cdef(y,g,skip,PARAMS);s.finish_filter_chain(0,y)
        with self.assertRaisesRegex(RuntimeError,"filter publication identity"):s.publish_frame(0,bytes(bytearray(y)))
        with self.assertRaises(RuntimeError):s.close()
        self.assertIsNone(s.filters.publication);self.assertIsNone(s.filters.chain)
        self.assertTrue(s.d.context_destroyed)
    def test_failure_chain_retirement(self):
        s=self.session();s.begin_filter_chain(0,self.raw,self.g,("deblock","restoration"))
        Combined.broken="filter"
        try:
            with self.assertRaisesRegex(RuntimeError,"injected filter failure"):s.deblock(self.raw,self.g,None,32,24,2)
            with self.assertRaises(RuntimeError):s.publish_frame(0,self.raw)
            with self.assertRaises(RuntimeError):s.close()
            self.assertTrue(s.d.context_destroyed)
        finally:Combined.broken=None
    def test_epoch_reuse_and_independent_portfolio(self):
        s=self.session();g=self.g;raw=self.raw;skip=[False]*(g[0]//32*(g[1]//32))
        s.begin_filter_chain(0,raw,g,("deblock","cdef"))
        y=s.deblock(raw,g,None,32,24,2);y=s.cdef(y,g,skip,PARAMS);s.finish_filter_chain(0,y);s.publish_frame(0,y)
        s.begin_frame(1,False,y)
        # No active chain: two independent candidate outputs must not reuse.
        before=s.filters.reused_uploads
        for params in ((4,4,1,3,1),PARAMS):
            self.assertEqual(s.cdef(y,g,skip,params),self.n.cdef(y,g,skip,params))
        self.assertEqual(s.filters.reused_uploads,before)
        s.publish_frame(1,y);s.close()

def smoke(lib,filter,small,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False);Combined.lib=C.CDLL(str(filter.resolve()));Combined.math=load_math(small)
    raw=fixture(G)*2;runs=[]
    prior=json.loads((Path(__file__).parent/"results/hw-r2-slice13-smoke/report.json").read_text())
    for idx,(label,tap) in enumerate((("wiener",YUV),("sgr",("sgr",0,-32,31)))):
        expected=None
        modes=("independent","chain","combined") if idx==0 else ("independent","chain")
        for mode in modes:
            projection="avx2" if mode=="combined" else "reference"
            with patch.dict(os.environ,{"GPU_AV1_CPU_PROJECTION":projection}):
                n=NativeCPU(lib,G,max_frames=8,qindex=160,hardware_mode="reference")
            Combined.native=n;Combined.broken=None
            flags=dict(BASE,GPU_AV1_CPU_PROJECTION=projection,GPU_AV1_EXPERIMENTAL_LOOP_FILTERS="1",
                GPU_AV1_EXPERIMENTAL_FILTER_CHAIN=str(int(mode!="independent")),GPU_AV1_EXPERIMENTAL_SMALL_SCORE=str(int(mode=="combined")),
                GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS="1",GPU_AV1_EXPERIMENTAL_FRONTIER="1",GPU_AV1_EXPERIMENTAL_CHILD_WAVES="1",
                GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE="1",GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY="1")
            with patch.dict(os.environ,flags),patch.object(gpu,"Device",Combined):
                v,y,l,m=execute(raw,(0,),n,motion,b"fake",gpu_adaptive=True,adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,
                   rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS,restoration=tap)
            if expected is None:expected=(v,y,l)
            need(expected==(v,y,l),"chain/combined exact parity")
            d=m["device"];f=d["loop_filters"];p=prior["runs"][2*idx+1]
            ledger=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode())
            need((sha(v),sha(y),ledger)==(p["ivf_sha256"],p["recon_sha256"],p["ledger_sha256"]),"prior independent parity")
            need(d["context_destroyed"] and d["frame_epoch"]["published"]==2 and not f["chain_active"] and not f["publication_pending"],"chain lifecycle")
            if mode=="independent":
                need(f["chain_frames"]==0 and f["stage_waits"]==f["launches"],"independent")
                baseline=f
            else:
                need(f["chain_frames"]==2 and f["reused_uploads"]==6 and f["saved_upload_bytes"]==6*G[0]*G[1]*3//2 and f["stage_waits"]==6,"actual chain reuse")
                need(baseline["upload_bytes"]-f["upload_bytes"]==f["saved_upload_bytes"] and f["download_bytes"]==baseline["download_bytes"] and f["launches"]==baseline["launches"],"measured transfers")
            if mode=="combined":
                need(d["small_ac"]>0 and m["codec_operations"]["counts"]["av1.anchor.adaptive:cpu.avx2.project_ac"]>0,"actual specialization consumption")
            runs.append(dict(label=label,mode=mode,bytes=len(v),metrics=m,ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=ledger))
            print("RUN",label,mode,len(v),f,"small_ac",d["small_ac"],flush=True)
        decode(out,label,v,y,bin_dir)
    (out/"report.json").write_text(json.dumps(dict(physical_cuda=False,geometry=G,frames=2,qindex=160,runs=runs,dual_decoder_exact=True),indent=2,sort_keys=True)+"\n")
if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("native","filter","small","motion"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path);a=p.parse_args()
    if a.out:smoke(a.native,a.filter,a.small,a.motion,a.out,a.bin_dir)
    else:NATIVE=a.native;FILTER=a.filter;SMALL=a.small;unittest.main(argv=[sys.argv[0]],verbosity=2)
