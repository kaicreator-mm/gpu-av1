"""A01 exact AVX2 projection, real codec snapshots and scoped process-time ABBA."""
import argparse,ctypes as C,json,os,random,sys,unittest
from pathlib import Path
from statistics import median
from time import process_time_ns
from unittest.mock import patch
from encode_cli import NativeCPU,execute,need,sha
from test_cdef import G,fixture,PARAMS
from test_hw_r2_integration import BASE
from test_codec_dispatch import decode
from hwcompute import PROJECT_AC,HardwareProfile,select
from codec_dispatch import CodecNative,CodecDispatch

def native(lib,mode,q=160):
    with patch.dict(os.environ,{"GPU_AV1_CPU_PROJECTION":mode}):
        return NativeCPU(lib,G,max_frames=8,qindex=q,hardware_mode="reference")
def compare(a,b,n,src,rec,basis,norm):
    x=(C.c_int*15)();y=(C.c_int*15)()
    r=a.project(n,src,rec,basis,norm,x);s=b.project(n,src,rec,basis,norm,y)
    need(r==s and (r!=0 or list(x)==list(y)),"projection parity")
    return r
class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a=native(LIB,"reference");cls.b=native(LIB,"avx2")
    def test_isa_gate(self):
        p=HardwareProfile("test",(0,),())
        self.assertEqual(select(PROJECT_AC,p,"reference")[0].id,"cpu.scalar.project_ac")
        with self.assertRaises(RuntimeError):select(PROJECT_AC,p,"avx2")
    def test_actual_basis_extremes(self):
        rng=random.Random(712)
        for q in (128,144,160,176,192,208,224,240):
            self.a.set_quantizer(q);self.b.set_quantizer(q)
            for n in (16,32,64):
                c=n*n
                for src,rec in (([255]*c,[0]*c),([0]*c,[255]*c),([128]*c,[128]*c),
                    ([rng.randrange(256) for _ in range(c)],[rng.randrange(256) for _ in range(c)])):
                    self.assertEqual(self.a.project_coeff(n,src,rec,0),self.b.project_coeff(n,src,rec,0))
    def test_signed_round_and_bounds(self):
        rng=random.Random(987)
        for n in (16,32,64):
            c=n*n
            for k in range(12):
                src=(C.c_int*c)(*([255]*c if k==0 else [rng.randrange(256) for _ in range(c)]))
                rec=(C.c_int*c)(*([0]*c if k==0 else [rng.randrange(256) for _ in range(c)]))
                v=[-128 if k==0 else rng.randint(-128,127) for _ in range(15*c)]
                b=(C.c_int*len(v))(*v);m=(C.c_int64*15)(*(sum(z*z for z in v[i*c:(i+1)*c]) for i in range(15)))
                self.assertEqual(compare(self.a,self.b,n,src,rec,b,m),0)
    def test_invalid_domain(self):
        n=16;c=n*n;src=(C.c_int*c)(*([128]*c));rec=(C.c_int*c)(*([127]*c))
        b=(C.c_int*(15*c))(*([1]*(15*c)));m=(C.c_int64*15)(*([c]*15))
        for obj,i,bad in ((src,7,256),(rec,5,-1),(b,14*c+7,-129),(b,15*c-1,128),(m,14,c+1)):
            prev=obj[i];obj[i]=bad
            self.assertNotEqual(compare(self.a,self.b,n,src,rec,b,m),0)
            obj[i]=prev
    def test_anchor_and_dispatch(self):
        self.a.set_quantizer(160);self.b.set_quantizer(160)
        r=CodecDispatch();w=CodecNative(self.b,r)
        for n in (16,32,64):
            src=bytes((i*17+i//n*23)%256 for i in range(n*n))
            for pred,pairs in ((128,None),(bytes([128])*len(src),[(0,0)])):
                self.assertEqual(w.adaptive_anchor(n,src,pred,pairs,0),self.a.adaptive_anchor(n,src,pred,pairs,0))
        self.assertEqual(r.report()["counts"]["av1.anchor.adaptive:cpu.avx2.project_ac"],6)
    def test_no_fallback(self):
        n=native(LIB,"avx2");n.project=lambda *a:2
        with self.assertRaises(RuntimeError):n.project_coeff(16,bytes(256),bytes(256),0)

def smoke(lib,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False);raw=fixture(G)*2
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
    captured={n:[] for n in (16,32,64)};original=NativeCPU.adaptive_anchor
    def capture(self,n,src,pred,pairs,ordinal):
        v=original(self,n,src,pred,pairs,ordinal)
        item=(bytes(src),bytes(v[2]))
        if len(captured[n])<8 and item not in captured[n]:captured[n].append(item)
        return v
    results=[];expected=None
    for mode in ("reference","avx2"):
        n=native(lib,mode)
        flags=dict(BASE,GPU_AV1_CPU_PROJECTION=mode,GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER="1",
                   GPU_AV1_EXPERIMENTAL_CHILD_WAVES="1",GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS="1")
        with patch.dict(os.environ,flags),patch.object(NativeCPU,"adaptive_anchor",capture if mode=="reference" else original):
            v,y,l,m=execute(raw,(0,),n,motion,**opts)
        if expected is None:expected=(v,y,l)
        need(expected==(v,y,l),"codec exact parity")
        results.append(dict(mode=mode,metrics=m,hardware=n.hardware_report()))
        print("RUN",mode,len(v),m["wall_ms"],m["codec_operations"]["counts"],flush=True)
    prior=json.loads((Path(__file__).parent/"results/hw-r2-slice08-smoke/cpu-cost-report.json").read_text())
    need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"historical exact")
    decode(out,"projection",v,y,bin_dir)
    a=native(lib,"reference");b=native(lib,"avx2")
    bench=[]
    for n,items in captured.items():
        need(len(items)==8,"actual distinct snapshots")
        c=n*n;basis,norm=a._small()[1] if n==16 else a.basis[n]
        data=[((C.c_int*c)(*src),(C.c_int*c)(*rec)) for src,rec in items]
        for src,rec in data:need(compare(a,b,n,src,rec,basis,norm)==0,"real snapshot parity")
        samples={"reference":[],"avx2":[]};loops=128
        for repeat in range(3):
            for mode,obj in (("reference",a),("avx2",b),("avx2",b),("reference",a)):
                dst=(C.c_int*15)();start=process_time_ns()
                for _ in range(loops):
                    for src,rec in data:
                        if obj.project(n,src,rec,basis,norm,dst):raise RuntimeError("benchmark failure")
                samples[mode].append(process_time_ns()-start)
        speed=median(samples["reference"])/median(samples["avx2"])
        bench.append(dict(size=n,distinct_snapshots=len(items),calls_per_arm=loops*len(items),samples_ns=samples,ratio=speed))
        print("BENCH",json.dumps(bench[-1]),flush=True)
    r=dict(physical_cuda=False,geometry=G,frames=2,qindex=160,input_sha256=sha(raw),ivf_sha256=sha(v),
           recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),bytes=len(v),
           runs=results,bench=bench,protocol="3 ABBA sequences, process_time_ns, pre-marshalled actual projection requests, includes ctypes call",dual_decoder_exact=True)
    (out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",required=True,type=Path);p.add_argument("--motion",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.out:smoke(a.native,a.motion,a.out,a.bin_dir)
    else:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
