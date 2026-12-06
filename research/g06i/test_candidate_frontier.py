"""Real leaf scheduling, mixed group transport and fail-closed protocol.

CPU-emulated Driver validates host scheduling and ABI; not CUDA execution.
"""
import argparse,ctypes as C,json,struct,subprocess,sys,unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from encode_cli import NativeCPU,execute,need,sha
from test_adaptive_gpu import Emulator,descriptor
from test_fractional_batch_units import FakeDevice
from test_cdef import fixture,G,PARAMS
from candidate_frontier import Request,plan,MAX_INPUT,MAX_OUTPUT
import adaptive_gpu as gpu,ac_wire as ac,inverse_cli as abi

class FrontierEmulator(Emulator):
    def invoke(self,f,g,b,args,stream):
        if f!="adaptive_frontier":return super().invoke(f,g,b,args,stream)
        assert 2<=g<=6 and b==64 and args[2].value==g
        FakeDevice.invoke(self,f,g,b,args,stream)
        if self.broken=="launch":raise RuntimeError("injected launch")
        inp,out=args[0].value,args[1].value
        raw=self.content[inp];ds=[];pixels=[];offsets=[]
        for i in range(g):
            off,k,c,dst=struct.unpack_from("<IIII",raw,16*i)
            n,q=struct.unpack_from("<ii",raw,off)
            assert 0<=k<c<=2 and n in (16,32,64)
            coeff=[0]*min(n,32)**2
            for pos,v in zip(ac.scan_for(n),struct.unpack_from("<16i",raw,off+8+64*k)):coeff[pos]=v
            p=off+8+64*c
            src=raw[p:p+n*n];pred=raw[p+n*n:p+2*n*n]
            assert len(src)==len(pred)==n*n
            ds.append(dict(size=n,qindex=q,ordinal=i,coeff=coeff,prediction=list(pred)))
            pixels.append(src);offsets.append(dst)
        buf=C.create_string_buffer(g*abi.OUT*4)
        assert self.native.inverse(abi.packed(ds),buf,g,1)==0
        result=bytearray(offsets[-1]+12+len(pixels[-1]))
        for i,(dst,src) in enumerate(zip(offsets,pixels)):
            ticket,e=struct.unpack_from("<ii",buf.raw,i*abi.OUT*4)
            rec=struct.unpack_from("<"+"i"*len(src),buf.raw,(i*abi.OUT+5122)*4)
            sse=sum((a-b)**2 for a,b in zip(src,rec)) if not e else -1
            struct.pack_into("<iii",result,dst,ticket,e,sse)
            if not e:result[dst+12:dst+12+len(src)]=bytes(rec)
        if self.broken=="identity":struct.pack_into("<i",result,offsets[-1],999)
        if self.broken=="sse":struct.pack_into("<i",result,offsets[-1]+8,-2)
        self.content[out]=bytes(result)

def requests():
    result=[]
    for p,n in enumerate((64,32,16)):
        a=descriptor(n,160,7+p);v=a["coeff"][:];v[ac.scan_for(n)[1]]=-7
        result.append(Request(0,2,3,p,7+p,n,160,bytes((i*17)%256 for i in range(n*n)),bytes(a["prediction"]),(tuple(a["coeff"]),tuple(v))))
    return tuple(result)
class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,G,qindex=160)
    def setUp(self):
        FrontierEmulator.native=self.n;FrontierEmulator.broken=None
        self.p=patch.object(gpu,"Device",FrontierEmulator);self.p.start();self.addCleanup(self.p.stop)
        self.env=patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1","GPU_AV1_EXPERIMENTAL_SERIAL":"0","GPU_AV1_PROFILE_STAGES":"0"});self.env.start();self.addCleanup(self.env.stop)
    def test_plan_bounds_identity(self):
        rs=requests();raw,length,tickets=plan(rs,ac.scan_for,ac.validate_coeff)
        self.assertEqual(len(tickets),6);self.assertLessEqual(len(raw),MAX_INPUT);self.assertLessEqual(length,MAX_OUTPUT)
        for i,t in enumerate(tickets):
            off,k,c,dst=struct.unpack_from("<IIII",raw,16*i)
            self.assertEqual((k,c,dst),(t.local,2,t.offset))
            self.assertEqual(struct.unpack_from("<ii",raw,off),(t.request.size,160))
    def test_dependency_rejection(self):
        rs=requests()
        for bad in ((rs[0],replace(rs[1],frame=1)),(rs[0],replace(rs[1],x=4)),(rs[0],replace(rs[1],qindex=128)),(rs[0],rs[0]),(replace(rs[0],pred=bytearray(rs[0].pred)),),()):
            with self.assertRaises(RuntimeError):plan(bad,ac.scan_for,ac.validate_coeff)
    def test_mixed_actual_parity(self):
        rs=requests();d=gpu.AdaptiveGPU(b"fake",self.n)
        got=d.score_frontier(rs)
        for r,values in zip(rs,got):
            expect=self.n.candidates([dict(size=r.size,qindex=r.qindex,ordinal=r.ordinal,coeff=list(v),prediction=list(r.pred)) for v in r.vectors])
            for a,b in zip(values,expect):
                self.assertEqual(a["ordinal"],r.ordinal);self.assertEqual(a["recon"],b["recon"])
                self.assertEqual(a["sse"],self.n.sse(r.size,r.src,b["recon"]))
        m=d.close();self.assertEqual(m["launches"],1);self.assertEqual(m["frontier_saved_launches"],2);self.assertEqual(m["frontier_ac"],6)
    def test_single_group_compatibility(self):
        d=gpu.AdaptiveGPU(b"fake",self.n);r=requests()[0]
        got=d.score_frontier((r,))[0]
        self.assertEqual(got,d.score_candidates(r.size,r.src,r.pred,list(r.vectors),r.ordinal))
        m=d.close();self.assertEqual(m["launches"],2);self.assertEqual(m["frontier_batches"],0)
    def test_failure_no_partial_publication(self):
        for kind in ("identity","short","launch","sse"):
            FrontierEmulator.broken=kind;d=gpu.AdaptiveGPU(b"fake",self.n)
            with self.assertRaises(RuntimeError):d.score_frontier(requests())
            self.assertTrue(d.failed)
            with self.assertRaises(RuntimeError):d.score_frontier(requests())
            with self.assertRaises(RuntimeError):d.close()
            self.assertTrue(d.d.context_destroyed)
    def test_configuration_guard(self):
        with patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_SERIAL":"1"}):
            with self.assertRaises(RuntimeError):gpu.AdaptiveGPU(b"fake",self.n)
    def test_stage_timing(self):
        with patch.dict("os.environ",{"GPU_AV1_PROFILE_STAGES":"1"}):
            d=gpu.AdaptiveGPU(b"fake",self.n)
            d.score_frontier(requests());d.score_frontier((requests()[0],))
            t=d.close()["stage_timing"]
            self.assertEqual(t["count"],2)
            self.assertEqual(t["ns"]["device_interval"],1000000)
            self.assertTrue(t["device_interval_is_overlapping"])

def smoke(lib,motion,out,bin_dir,timing=False):
    out.mkdir(parents=True,exist_ok=False);raw=fixture(G)*2
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
    runs=[];expected=None
    for mode in ("cpu","serial-groups","frontier"):
        n=NativeCPU(lib,G,max_frames=8,qindex=160)
        if mode=="cpu":v,y,l,m=execute(raw,(0,),n,motion,**opts)
        else:
            FrontierEmulator.native=n;FrontierEmulator.broken=None
            with patch.object(gpu,"Device",FrontierEmulator),patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1" if mode=="frontier" else "0","GPU_AV1_EXPERIMENTAL_SERIAL":"0","GPU_AV1_PROFILE_STAGES":"1" if timing else "0"}):
                v,y,l,m=execute(raw,(0,),n,motion,b"fake",gpu_adaptive=True,**opts)
            need(n.calls["native_ac"]==0,"no implicit AC fallback")
        if expected is None:expected=(v,y,l)
        need((v,y,l)==expected,"actual ledger/IVF/recon parity")
        runs.append(dict(mode=mode,metrics=m))
        print("RUN",mode,json.dumps(m),flush=True)
    baseline=runs[1]["metrics"]["device"];new=runs[2]["metrics"]["device"]
    need(new["ac"]==baseline["ac"]==9799,"same candidates")
    need(baseline["launches"]-new["launches"]==new["frontier_saved_launches"]>0,"actual launch reduction")
    if timing:
        for d in (baseline,new):
            need(d["stage_timing"]["count"]==d["launches"] and d["stage_timing"]["device_interval_is_overlapping"],"stage count")
    prior=json.loads((Path(__file__).parent/"results/adaptive-fused-v100-smoke/report.json").read_text())
    need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"historical exact")
    f=out/"frontier.ivf";f.write_bytes(v)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        need(Path(str(f)+"."+suf).read_bytes()==y,"decoder "+exe)
    r=dict(physical_cuda=False,geometry=G,frames=2,qindex=160,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),bytes=len(v),runs=runs,dual_decoder_exact=True)
    (out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
    print("REPORT",json.dumps(r),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--motion",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path);p.add_argument("--timing",action="store_true")
    a=p.parse_args()
    if a.out:smoke(a.native,a.motion,a.out,a.bin_dir,a.timing)
    else:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
