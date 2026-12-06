"""HW-R2 S03/S05: independent inter-child numerical work, causal RD."""
import argparse,json,sys,unittest,subprocess
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
from encode_cli import NativeCPU,execute,need,sha
from test_candidate_frontier import FrontierEmulator,requests
from test_cdef import G,fixture,PARAMS
from score_scheduler import ScheduledCPU
from candidate_frontier import plan
import adaptive_gpu as gpu,ac_wire as ac

def child_requests():
    rs=requests()
    # Two nonoverlapping TX32 children of a TX64 inter root.
    r=rs[1]
    a=replace(r,frame=1,reference_epoch=0,plane=0,x=4,y=4,trial=((64,(0,0)),(None,)*4),child=(0,0,64))
    b=replace(a,child=(2,0,64))
    return (a,b)

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,G,qindex=160)
    def setUp(self):
        FrontierEmulator.native=self.n;FrontierEmulator.broken=None
        self.p=patch.object(gpu,"Device",FrontierEmulator);self.p.start();self.addCleanup(self.p.stop)
        self.e=patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1","GPU_AV1_EXPERIMENTAL_CHILD_WAVES":"1","GPU_AV1_EXPERIMENTAL_SERIAL":"0","GPU_AV1_PROFILE_STAGES":"0"});self.e.start();self.addCleanup(self.e.stop)
    def test_child_domain(self):
        a,b=child_requests();plan((a,b),ac.scan_for,ac.validate_coeff)
        for bad in (replace(b,child=(1,0,64)),replace(b,child=(3,0,64)),replace(b,child=()),replace(b,plane=1),replace(b,trial=((64,(16,0)),(None,)*4))):
            with self.assertRaises(RuntimeError):plan((a,bad),ac.scan_for,ac.validate_coeff)
        with self.assertRaises(RuntimeError):plan(tuple(replace(r,reference_epoch=-1) for r in (a,b)),ac.scan_for,ac.validate_coeff)
    def test_cpu_and_frontier_child_parity(self):
        rs=child_requests();s=ScheduledCPU(self.n);token=s.submit_score_wave(rs)
        expected=tuple(s.consume_score_wave(token,r) for r in rs)
        d=gpu.AdaptiveGPU(b"fake",self.n);token=d.submit_score_wave(rs)
        got=tuple(d.consume_score_wave(token,r) for r in rs)
        for aa,bb in zip(expected,got):
            for a,b in zip(aa,bb):
                for k in ("ordinal","status","recon","sse"):self.assertEqual(a[k],b[k])
        m=d.close();self.assertEqual(m["launches"],1)
        self.assertEqual(m["score_scheduler"]["child_groups"],2)
        self.assertEqual(m["score_scheduler"]["frontier_pack_count"],1)
        self.assertEqual(s.wave.report()["frontier_pack_count"],0)
    def test_child_failure(self):
        d=gpu.AdaptiveGPU(b"fake",self.n);FrontierEmulator.broken="identity"
        with self.assertRaises(RuntimeError):d.submit_score_wave(child_requests())
        self.assertEqual(d.wave.pending,())
        self.assertTrue(d.failed)
        with self.assertRaises(RuntimeError):d.close()
    def test_policy_guard(self):
        with patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_FRONTIER":"0"}):
            with self.assertRaises(RuntimeError):gpu.AdaptiveGPU(b"fake",self.n)
    def test_pack_reuse(self):
        from unittest.mock import patch as mock_patch
        import score_scheduler
        original=score_scheduler.pack_validated
        with mock_patch.object(score_scheduler,"pack_validated",wraps=original) as spy:
            d=gpu.AdaptiveGPU(b"fake",self.n);rs=child_requests()
            token=d.submit_score_wave(rs)
            for r in rs:d.consume_score_wave(token,r)
            self.assertEqual(spy.call_count,1)
            d.close()

def smoke(lib,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False);raw=fixture(G)*2
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
    runs=[];expected=None
    for mode in ("cpu_reference","cpu_child","gpu_root","gpu_child"):
        n=NativeCPU(lib,G,max_frames=8,qindex=160)
        isgpu=mode.startswith("gpu")
        FrontierEmulator.native=n;FrontierEmulator.broken=None
        with patch.object(gpu,"Device",FrontierEmulator),patch.dict("os.environ",{
            "GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER":str(int(mode=="cpu_child")),
            "GPU_AV1_EXPERIMENTAL_FRONTIER":str(int(isgpu)),
            "GPU_AV1_EXPERIMENTAL_CHILD_WAVES":str(int(mode.endswith("child"))),
            "GPU_AV1_EXPERIMENTAL_SERIAL":"0","GPU_AV1_PROFILE_STAGES":"0"}):
            v,y,l,m=execute(raw,(0,),n,motion,b"fake" if isgpu else None,gpu_adaptive=isgpu,**opts)
        if expected is None:expected=(v,y,l)
        need(expected==(v,y,l),"child wave codec parity")
        if isgpu:need(n.calls["native_ac"]==0,"unexpected CPU AC fallback")
        runs.append(dict(mode=mode,metrics=m))
        print("RUN",mode,json.dumps(m),flush=True)
    cpu=runs[1]["metrics"]["score_scheduler"]["wave"]
    old=runs[2]["metrics"]["device"];new=runs[3]["metrics"]["device"]
    w=new["score_scheduler"]
    for k in ("child_waves","child_groups","child_candidates"):need(cpu[k]==w[k] and w[k]>0,"same child work")
    need(old["ac"]==new["ac"]==9799 and new["launches"]<old["launches"]==4603,"launch reduction")
    need(w["frontier_pack_count"]==new["frontier_batches"],"one pack per mixed dispatch")
    prior=json.loads((Path(__file__).parent/"results/hw-r2-slice02-smoke/report.json").read_text())
    need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"historical exact")
    f=out/"children.ivf";f.write_bytes(v)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        need(Path(str(f)+"."+suf).read_bytes()==y,"decoder "+exe)
    r=dict(physical_cuda=False,geometry=G,frames=2,qindex=160,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),
           ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),bytes=len(v),runs=runs,dual_decoder_exact=True)
    (out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
    print("REPORT",json.dumps(r),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--motion",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.out:smoke(a.native,a.motion,a.out,a.bin_dir)
    else:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
