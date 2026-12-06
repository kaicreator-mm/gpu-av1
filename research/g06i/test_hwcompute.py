"""HW-R1 first actual operation, runtime ISA selection and staged GPU protocol.

The fake device is a host ABI emulator; event timing in that test is synthetic.
"""
import argparse,ctypes as C,json,random,subprocess,sys,unittest
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,need,sha
from hwcompute import BYTE_SSE,HardwareProfile,Operation,Variant,Registry,select
from test_adaptive_gpu import Emulator,descriptor
from test_cdef import G,fixture,PARAMS
import adaptive_gpu as gpu

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ref=NativeCPU(LIB,G,qindex=160,hardware_mode="reference")
        cls.auto=NativeCPU(LIB,G,qindex=160,hardware_mode="auto")
    def test_eligibility_and_explicit_policy(self):
        p=HardwareProfile("test",(0,),())
        self.assertEqual(select(BYTE_SSE,p,"auto")[0].id,"cpu.scalar.byte_sse")
        with self.assertRaises(RuntimeError):select(BYTE_SSE,p,"avx2")
        p=HardwareProfile("test",(0,),("avx2",))
        self.assertEqual(select(BYTE_SSE,p,"reference")[0].id,"cpu.scalar.byte_sse")
        self.assertEqual(select(BYTE_SSE,p,"auto")[0].id,"cpu.avx2.byte_sse")
        self.assertEqual(select(BYTE_SSE,p,"avx2")[0].qualification,"host_candidate")
        with self.assertRaises(RuntimeError):select(BYTE_SSE,p,"fastest")
    def test_registry_extension(self):
        op=Operation("av1.test", (16,), "test operation")
        r=Variant("ref",op.id,"ref",(),"bit_exact","reference")
        a=Variant("isa",op.id,"isa",("avx2",),"bit_exact","host_candidate",1)
        future=Variant("future",op.id,"future",(),"bit_exact","unqualified",99)
        strategy=Variant("strategy",op.id,"strategy",(),"strategy","host_candidate",99)
        reg=Registry((op,),(r,a,future,strategy))
        p=HardwareProfile("test",(0,),("avx2",))
        self.assertEqual(reg.select(op,p,"auto")[0],a)
        with self.assertRaises(RuntimeError):reg.select(op,p,"future")
        with self.assertRaises(RuntimeError):reg.select(op,p,"strategy")
        with self.assertRaises(RuntimeError):Registry((op,),(a,))
    def test_exact_pixel_domain(self):
        rng=random.Random(227)
        for n in BYTE_SSE.sizes:
            cases=[(bytes(n*n),bytes([255])*(n*n)),(bytes([255])*(n*n),bytes(n*n)),(bytes([17])*(n*n),bytes([17])*(n*n))]
            cases.extend((bytes(rng.randrange(256) for _ in range(n*n)),bytes(rng.randrange(256) for _ in range(n*n))) for _ in range(50))
            for a,b in cases:
                expected=sum((x-y)**2 for x,y in zip(a,b))
                self.assertEqual(self.ref.byte_sse(n,a,b),expected)
                self.assertEqual(self.auto.byte_sse(n,a,b),expected)
        if "avx2" in self.auto.hw_profile.isa:
            self.assertEqual(self.auto.hardware_report()["variant"],"cpu.avx2.byte_sse")
            f=self.auto._byte_sse;out=C.c_int64()
            self.assertNotEqual(f(8,bytes(64),bytes(64),C.byref(out)),0)
        else:self.assertEqual(self.auto.hardware_report()["variant"],"cpu.scalar.byte_sse")
        with self.assertRaises(RuntimeError):self.auto.byte_sse(16,bytes(255),bytes(256))
    def test_stage_measurement_and_identity(self):
        Emulator.native=self.ref;Emulator.broken=None
        with patch.object(gpu,"Device",Emulator),patch.dict("os.environ",{"GPU_AV1_PROFILE_STAGES":"1","GPU_AV1_EXPERIMENTAL_SERIAL":"0"}):
            d=gpu.AdaptiveGPU(b"fake",self.ref)
            a=descriptor(16,160,0);src=a["prediction"];v=a["coeff"]
            got=d.score_candidates(16,src,src,[v],0)
            expected=self.ref.candidates([a])[0]
            self.assertEqual(got[0]["recon"],expected["recon"])
            self.assertEqual(got[0]["sse"],self.ref.byte_sse(16,src,expected["recon"]))
            t=d.close()["stage_timing"]
            self.assertEqual(t["count"],1)
            self.assertEqual(t["ns"]["device_interval"],500000)
            self.assertTrue(t["device_interval_is_overlapping"])
            self.assertTrue(all(v>=0 for v in t["ns"].values()))
    def test_stage_measurement_disabled(self):
        Emulator.native=self.ref;Emulator.broken=None
        with patch.object(gpu,"Device",Emulator),patch.dict("os.environ",{"GPU_AV1_PROFILE_STAGES":"0","GPU_AV1_EXPERIMENTAL_SERIAL":"0"}):
            d=gpu.AdaptiveGPU(b"fake",self.ref)
            self.assertNotIn("stage_timing",d.close())
    def test_no_isa_silent_fallback(self):
        if "avx2" not in self.auto.hw_profile.isa:self.skipTest("host lacks AVX2")
        n=NativeCPU(LIB,G,qindex=160,hardware_mode="avx2")
        n._byte_sse=lambda *args:2
        with self.assertRaisesRegex(RuntimeError,"byte SSE result"):
            n.byte_sse(16,bytes(256),bytes(256))
        self.assertEqual(n.hardware_report()["variant"],"cpu.avx2.byte_sse")

def smoke(lib,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False)
    raw=fixture(G)*2
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,
              deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
    runs=[];expected=None
    for mode in ("reference","auto"):
        n=NativeCPU(lib,G,max_frames=8,qindex=160,hardware_mode=mode)
        v,y,l,m=execute(raw,(0,),n,motion,**opts)
        if expected is None:expected=(v,y,l)
        need(expected==(v,y,l),"hardware CPU codec parity")
        h=n.hardware_report();need(h["sse_calls"]>0,"actual SSE dispatch")
        runs.append(dict(mode=mode,hardware=h,metrics=m))
        print("RUN",mode,json.dumps(runs[-1]),flush=True)
    prior=json.loads((Path(__file__).parent/"results/adaptive-fused-v100-smoke/report.json").read_text())
    need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"historical exact")
    f=out/"hardware.ivf";f.write_bytes(v)
    for exe,args,suffix in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        need(Path(str(f)+"."+suffix).read_bytes()==y,"decoder "+exe)
    report=dict(geometry=G,frames=2,qindex=160,bytes=len(v),input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),
        ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),runs=runs,dual_decoder_exact=True,physical_cuda=False)
    (out/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    print("REPORT",json.dumps(report),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--motion",type=Path)
    p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.out:smoke(a.native,a.motion,a.out,a.bin_dir)
    else:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
