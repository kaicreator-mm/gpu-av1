"""A02 shared host arithmetic plus actual scheduled transport; no CUDA device."""
import argparse,ctypes as C,json,random,struct,sys,unittest
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,need,sha
from test_cdef import G,fixture,PARAMS
from test_hw_r2_integration import BASE,IntegratedEmulator
from test_fractional_batch_units import FakeDevice
from test_candidate_frontier import requests
from test_resident_source import frame_requests
from test_codec_dispatch import decode
import adaptive_gpu as gpu,ac_wire as ac,inverse_cli as abi

class SmallEmulator(IntegratedEmulator):
    math=None
    def invoke(self,f,g,b,args,stream):
        if not f.endswith("_small"):return super().invoke(f,g,b,args,stream)
        FakeDevice.invoke(self,f,g,b,args,stream)
        assert b==32 and 1<=g<=6 and args[2].value==g
        if self.broken=="launch":raise RuntimeError("injected small launch")
        raw=self.content[args[0].value]
        resident=f=="adaptive_resident_small";compact=f=="adaptive_score_small"
        records=[]
        for i in range(g):
            if compact:
                n,q=struct.unpack_from("<ii",raw);off,k,c,dst=0,i,g,i*(12+n*n)
            elif resident:
                off,k,c,dst,source_off,stride=struct.unpack_from("<6I",raw,i*24)
            else:off,k,c,dst=struct.unpack_from("<4I",raw,i*16)
            n,q=struct.unpack_from("<ii",raw,off);assert n in (16,32)
            coeff=struct.unpack_from("<16i",raw,off+8+k*64);p=off+8+c*64
            if resident:
                source=self.content[args[3].value][source_off:];pred=raw[p:p+n*n]
            else:
                source=raw[p:p+n*n];stride=n;pred=raw[p+n*n:p+2*n*n]
            status,sse,rec=call_math(self.math,n,q,coeff,source,stride,pred)
            records.append((dst,status,sse,rec))
        result=bytearray(records[-1][0]+12+len(records[-1][3]))
        for i,(dst,e,sse,rec) in enumerate(records):
            struct.pack_into("<iii",result,dst,i,e,sse)
            if not e:result[dst+12:dst+12+len(rec)]=rec
        if self.broken=="identity":struct.pack_into("<i",result,records[-1][0],999)
        self.content[args[1].value]=bytes(result)

def load_math(path):
    f=C.CDLL(str(path.resolve())).sparse_score_host
    f.argtypes=[C.c_int,C.c_int,C.POINTER(C.c_int),C.c_void_p,C.c_uint,C.c_void_p,C.c_void_p,C.POINTER(C.c_int)]
    f.restype=C.c_int;return f

def call_math(fn,n,q,coeff,source,stride,pred):
    assert len(source)>=(n-1)*stride+n and len(pred)==n*n
    c=(C.c_int*16)(*coeff);out=C.create_string_buffer(n*n);s=C.c_int(-1)
    e=fn(n,q,c,source,stride,pred,out,C.byref(s));return e,s.value,out.raw

def compare(native,fn,n,q,c,src,stride,pred):
    full=[0]*n*n
    for p,v in zip(ac.scan_for(n),c):full[p]=v
    raw=abi.packed([dict(size=n,qindex=q,ordinal=0,coeff=full,prediction=list(pred))])
    out=C.create_string_buffer(abi.OUT*4)
    need(native.inverse(raw,out,1,1)==0,"native reference invocation")
    ticket,e=struct.unpack_from("<ii",out.raw);need(ticket==0,"reference ticket")
    got,sse,rec=call_math(fn,n,q,c,src,stride,pred)
    need(got==e,"exact arithmetic error precedence")
    if not e:
        expected=bytes(struct.unpack_from("<"+"i"*(n*n),out.raw,5122*4))
        need(rec==expected,"exact recon")
        pixels=b"".join(src[i*stride:i*stride+n] for i in range(n))
        need(sse==sum((a-b)**2 for a,b in zip(pixels,expected)),"exact SSE")
    else:need(sse==-1,"error sentinel")
    return e

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.n=NativeCPU(LIB,G,qindex=160);cls.fn=load_math(MATH)
        SmallEmulator.math=cls.fn;SmallEmulator.native=cls.n;SmallEmulator.broken=None
    def test_exact_math(self):
        rng=random.Random(712);valid=failed=0
        for n in (16,32):
            for q in range(128,241,16):
                cases=[[0]*16,[1023]+[63]*15,[-1023]+[-63]*15]
                for k in range(16):
                    for v in (-63,63):
                        a=[0]*16;a[k]=v;cases.append(a)
                for _ in range(80):
                    cases.append([rng.randint(-1023,1023)]+[rng.randint(-63,63) if rng.random()<.65 else 0 for _ in range(15)])
                for c in cases:
                    stride=n+7
                    src=bytes(rng.randrange(256) for _ in range(stride*n))
                    pred=bytes(rng.randrange(256) for _ in range(n*n))
                    e=compare(self.n,self.fn,n,q,c,src,stride,pred)
                    valid+=not e;failed+=bool(e)
        self.assertGreater(valid,0);self.assertGreater(failed,0)
        print("MATH_CASES",valid,failed,flush=True)
    def test_zero_rows(self):
        for n in (16,32):
            for q in (128,240):
                for c in ([0]*16,[1]+[0]*15,[0,1]+[0]*14):
                    compare(self.n,self.fn,n,q,c,bytes(n*n),n,bytes([128])*(n*n))
    def test_mixed_and_generic(self):
        with patch.object(gpu,"Device",SmallEmulator),patch.dict("os.environ",dict(BASE,GPU_AV1_EXPERIMENTAL_FRONTIER="1",GPU_AV1_EXPERIMENTAL_SMALL_SCORE="1")):
            d=gpu.AdaptiveGPU(b"fake",self.n)
            rs=requests()
            for group in (rs,rs[1:],rs[-1:]):
                got=d.score_frontier(group)
                for r,values in zip(group,got):
                    for v,a in zip(r.vectors,values):
                        ref=self.n.candidates([dict(size=r.size,qindex=r.qindex,ordinal=r.ordinal,coeff=list(v),prediction=list(r.pred))])[0]
                        self.assertEqual(a["recon"],ref["recon"])
                        self.assertEqual(a["sse"],self.n.byte_sse(r.size,r.src,ref["recon"]))
            m=d.close()
            self.assertEqual((m["launches"],m["small_batches"],m["small_ac"],m["small_generic_ac"]),(3,2,6,6))
    def test_resident_and_failure(self):
        raw=fixture(G)
        with patch.object(gpu,"Device",SmallEmulator),patch.dict("os.environ",dict(BASE,GPU_AV1_EXPERIMENTAL_FRONTIER="1",GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE="1",GPU_AV1_EXPERIMENTAL_SMALL_SCORE="1")):
            d=gpu.AdaptiveGPU(b"fake",self.n);d.begin_frame(0,True,None);d.stage_source(0,raw)
            d.score_frontier(frame_requests(raw)[1:])
            d.publish_frame(0,raw);m=d.close();self.assertEqual(m["small_ac"],4)
            d=gpu.AdaptiveGPU(b"fake",self.n);d.begin_frame(0,True,None);d.stage_source(0,raw)
            SmallEmulator.broken="identity"
            try:
                with self.assertRaises(RuntimeError):d.score_frontier(frame_requests(raw)[1:])
                self.assertEqual(d.wave.pending,())
                with self.assertRaises(RuntimeError):d.close()
            finally:SmallEmulator.broken=None
    def test_serial_exclusion(self):
        from test_symbol_driver import SerialEmulator
        SerialEmulator.native=self.n
        with patch.object(gpu,"Device",SerialEmulator),patch.dict("os.environ",dict(BASE,GPU_AV1_EXPERIMENTAL_SMALL_SCORE="1",GPU_AV1_EXPERIMENTAL_SERIAL="1")):
            with self.assertRaises(RuntimeError):gpu.AdaptiveGPU(b"fake",self.n)

def smoke(lib,math,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False);raw=fixture(G)*2
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
    SmallEmulator.math=load_math(math);runs=[];expected=None
    for mode in ("cpu","generic","small"):
        n=NativeCPU(lib,G,max_frames=8,qindex=160);isgpu=mode!="cpu"
        SmallEmulator.native=n;SmallEmulator.broken=None
        flags=dict(BASE,GPU_AV1_EXPERIMENTAL_FRONTIER=str(int(isgpu)),GPU_AV1_EXPERIMENTAL_CHILD_WAVES=str(int(isgpu)),
                   GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE=str(int(isgpu)),GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY=str(int(isgpu)),
                   GPU_AV1_EXPERIMENTAL_SMALL_SCORE=str(int(mode=="small")),GPU_AV1_PROFILE_STAGES=str(int(isgpu)))
        with patch.dict("os.environ",flags),patch.object(gpu,"Device",SmallEmulator):
            v,y,l,m=execute(raw,(0,),n,motion,b"fake" if isgpu else None,gpu_adaptive=isgpu,**opts)
        if expected is None:expected=(v,y,l)
        need(expected==(v,y,l),"codec parity")
        if isgpu:need(n.calls["native_ac"]==0 and m["device"]["context_destroyed"],"GPU protocol cleanup")
        runs.append(dict(mode=mode,metrics=m))
        print("RUN",mode,len(v),{k:m["device"][k] for k in ("launches","ac","small_batches","small_ac","small_by_size","small_generic_ac")} if isgpu else {},flush=True)
    a,b=(r["metrics"]["device"] for r in runs[1:])
    for k in ("launches","ac","upload_bytes","download_bytes"):need(a[k]==b[k],"same dispatch/transport")
    need(b["small_ac"]+b["small_generic_ac"]==b["ac"]==9799 and b["small_ac"]>0,"coverage")
    need(b["stage_timing"]["count"]==b["launches"] and b["buffer_transaction"]["completed"]==b["launches"],"completion")
    prior=json.loads((Path(__file__).parent/"results/hw-r2-slice10-smoke/report.json").read_text())
    need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"historical parity")
    decode(out,"small",v,y,bin_dir)
    r=dict(physical_cuda=False,geometry=G,frames=2,qindex=160,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),
           ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),bytes=len(v),runs=runs,dual_decoder_exact=True)
    (out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--math",type=Path,required=True)
    p.add_argument("--motion",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.out:smoke(a.native,a.math,a.motion,a.out,a.bin_dir)
    else:LIB=a.native;MATH=a.math;unittest.main(argv=[sys.argv[0]],verbosity=2)
