"""HW-R2 common score wave tests and actual codec consumers.

Existing algorithms only. Fake CUDA driver executes the native inverse ABI.
"""
import argparse,json,sys,unittest,subprocess
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
from encode_cli import NativeCPU,execute,need,sha
from test_candidate_frontier import FrontierEmulator,requests
from test_cdef import G,fixture,PARAMS
from score_scheduler import ScoreWave,CPU,GPU_COMPACT,GPU_FRONTIER,execution_plan,ScheduledCPU
import ac_wire as ac,adaptive_gpu as gpu

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,G,qindex=160)
    def setUp(self):
        FrontierEmulator.native=self.n;FrontierEmulator.broken=None
        self.env=patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1","GPU_AV1_EXPERIMENTAL_SERIAL":"0","GPU_AV1_PROFILE_STAGES":"0","GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER":"0"})
        self.env.start();self.addCleanup(self.env.stop)
        self.dev=patch.object(gpu,"Device",FrontierEmulator);self.dev.start();self.addCleanup(self.dev.stop)
    def test_policy_plan(self):
        rs=requests();p=dict(capabilities=["sm70"],max_threads_per_block=1024)
        for policy,variant,count in (("cpu_reference",CPU,3),("cuda_compact",GPU_COMPACT,3),("cuda_frontier",GPU_FRONTIER,1)):
            b=execution_plan(rs,policy,p)
            self.assertEqual(len(b),count)
            self.assertTrue(all(x.implementation==variant for x in b))
            self.assertEqual(tuple(r for x in b for r in x.requests),rs)
        self.assertEqual(execution_plan(rs[:1],"cuda_frontier",p)[0].implementation,GPU_COMPACT)
        with self.assertRaises(RuntimeError):execution_plan(rs,"cuda_frontier",dict(p,capabilities=[]))
    def test_wave_order_and_reuse(self):
        s=ScheduledCPU(self.n);rs=requests();token=s.submit_score_wave(rs)
        self.assertEqual(s.wave.state,"complete")
        with self.assertRaises(RuntimeError):s.submit_score_wave(rs)
        self.assertEqual(s.wave.state,"poisoned")
        s=ScheduledCPU(self.n);token=s.submit_score_wave(rs)
        self.assertEqual(len(s.consume_score_wave(token,rs[0])),2)
        with self.assertRaises(RuntimeError):s.consume_score_wave(token,rs[2])
        self.assertEqual(s.wave.state,"poisoned")
        s=ScheduledCPU(self.n);token=s.submit_score_wave(rs)
        for r in rs:s.consume_score_wave(token,r)
        self.assertEqual(s.wave.state,"ready")
        t2=s.submit_score_wave(rs);self.assertNotEqual(t2,token)
        with self.assertRaises(RuntimeError):s.consume_score_wave(token,rs[0])
    def test_snapshot_identity(self):
        s=ScheduledCPU(self.n);rs=requests();token=s.submit_score_wave(rs)
        with self.assertRaises(RuntimeError):s.consume_score_wave(token,replace(rs[0]))
        self.assertTrue(s.wave.failed)
    def test_no_partial_result(self):
        rs=requests();w=ScoreWave("cpu_reference",ac.scan_for,ac.validate_coeff)
        real=ScheduledCPU(self.n);calls=[]
        def dispatch(b):
            calls.append(b)
            if len(calls)==2:raise RuntimeError("dispatch failure")
            return real._dispatch(b)
        with self.assertRaises(RuntimeError):w.execute(rs,dispatch)
        self.assertEqual(len(calls),2);self.assertEqual(w.pending,())
        self.assertTrue(w.failed)
    def test_cpu_cuda_exact(self):
        rs=requests();s=ScheduledCPU(self.n)
        token=s.submit_score_wave(rs);expected=tuple(s.consume_score_wave(token,r) for r in rs)
        for enabled in ("0","1"):
            with patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_FRONTIER":enabled}):
                d=gpu.AdaptiveGPU(b"fake",self.n)
                token=d.submit_score_wave(rs);actual=tuple(d.consume_score_wave(token,r) for r in rs)
                for aa,bb in zip(expected,actual):
                    for a,b in zip(aa,bb):
                        for k in ("ordinal","status","recon","sse"):self.assertEqual(a[k],b[k])
                m=d.close();self.assertEqual(m["launches"],1 if enabled=="1" else 3)
    def test_publish_waits_for_consumption(self):
        d=gpu.AdaptiveGPU(b"fake",self.n);d.begin_frame(0,True,None)
        rs=tuple(replace(r,trial=(64,(0,0))) for r in requests())
        token=d.submit_score_wave(rs)
        with self.assertRaises(RuntimeError):d.publish_frame(0,bytes(G[0]*G[1]*3//2))
        for r in rs:d.consume_score_wave(token,r)
        d.publish_frame(0,bytes(G[0]*G[1]*3//2))
        self.assertEqual(d.close()["frame_epoch"]["published"],1)
    def test_mixed_epoch_rejected_before_dispatch(self):
        d=gpu.AdaptiveGPU(b"fake",self.n);rs=requests()
        with self.assertRaises(RuntimeError):d.submit_score_wave((rs[0],replace(rs[1],frame=1)))
        self.assertEqual(d.d.launches,0)
        with self.assertRaises(RuntimeError):d.close()

def smoke(lib,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False)
    raw=fixture(G)*2
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
    runs=[];expected=None
    for mode in ("cpu_reference","cpu_scheduled","cuda_compact","cuda_frontier"):
        n=NativeCPU(lib,G,max_frames=8,qindex=160)
        isgpu=mode.startswith("cuda")
        FrontierEmulator.native=n;FrontierEmulator.broken=None
        with patch.object(gpu,"Device",FrontierEmulator),patch.dict("os.environ",{
            "GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER":str(int(mode=="cpu_scheduled")),
            "GPU_AV1_EXPERIMENTAL_FRONTIER":str(int(mode=="cuda_frontier")),
            "GPU_AV1_EXPERIMENTAL_SERIAL":"0","GPU_AV1_PROFILE_STAGES":"0"}):
            v,y,l,m=execute(raw,(0,),n,motion,b"fake" if isgpu else None,gpu_adaptive=isgpu,**opts)
        if expected is None:expected=(v,y,l)
        need(expected==(v,y,l),"scheduled codec parity")
        if isgpu:need(n.calls["native_ac"]==0,"unexpected CPU AC fallback")
        runs.append(dict(mode=mode,metrics=m))
        print("RUN",mode,json.dumps(m),flush=True)
    cpu=runs[1]["metrics"]["score_scheduler"]["wave"]
    gpu_wave=runs[3]["metrics"]["device"]["score_scheduler"]
    for k in ("waves","groups","candidates"):need(cpu[k]==gpu_wave[k] and cpu[k]>0,"same root work")
    need(runs[2]["metrics"]["device"]["launches"]==5583 and runs[3]["metrics"]["device"]["launches"]==4603,"historical launches")
    prior=json.loads((Path(__file__).parent/"results/hw-r2-slice01-smoke/report.json").read_text())
    need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"historical exact")
    f=out/"scheduled.ivf";f.write_bytes(v)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        need(Path(str(f)+"."+suf).read_bytes()==y,"decoder "+exe)
    r=dict(physical_cuda=False,geometry=G,frames=2,qindex=160,input_sha256=sha(raw),
           ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),
           bytes=len(v),runs=runs,dual_decoder_exact=True)
    (out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
    print("REPORT",json.dumps(r),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--motion",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.out:smoke(a.native,a.motion,a.out,a.bin_dir)
    else:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
