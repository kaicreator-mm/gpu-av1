"""Actual CPU native pairing and bounded SM70 scheduling; CUDA emulated."""
import argparse,json,sys,unittest,subprocess
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
from encode_cli import NativeCPU,execute,need,sha
from test_candidate_frontier import FrontierEmulator,requests
from test_cdef import G,fixture,PARAMS
from score_scheduler import ScheduledCPU,execution_plan,GPU_COMPACT,GPU_FRONTIER
from scheduling_policy import cpu_limits,sm70_limits,Observations,Limits
from hwcompute import HardwareProfile
import adaptive_gpu as gpu

class ResourceEmulator(FrontierEmulator):
    sm_count=80
    def __init__(self,cubin):
        super().__init__(cubin)
        # Explicit fixture hardware, not a physical V100 query.
        self.hardware_profile.update(sm_count=self.sm_count,warp_size=32,max_threads_per_sm=2048,
                                     shared_bytes_per_block=49152)

class Units(unittest.TestCase):
    @classmethod
    def setUpClass(cls):cls.n=NativeCPU(LIB,G,qindex=160)
    def setUp(self):
        ResourceEmulator.native=self.n;ResourceEmulator.broken=None;ResourceEmulator.sm_count=80
        self.p=patch.object(gpu,"Device",ResourceEmulator);self.p.start();self.addCleanup(self.p.stop)
        self.e=patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_FRONTIER":"1","GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY":"1","GPU_AV1_EXPERIMENTAL_CHILD_WAVES":"0","GPU_AV1_EXPERIMENTAL_SERIAL":"0","GPU_AV1_PROFILE_STAGES":"0"})
        self.e.start();self.addCleanup(self.e.stop)
    def test_cpu_limits(self):
        p=HardwareProfile("test",(0,),(),caches=(("2","Unified","1024K","64","0"),))
        self.assertEqual(cpu_limits(p,57364).groups,3)
        self.assertEqual(cpu_limits(replace(p,caches=()),57364).groups,1)
        self.assertEqual(cpu_limits(replace(p,caches=(("2","Unified","128K","64","0"),)),57364).groups,1)
        self.assertEqual(cpu_limits(p,57364).workers,1)
    def test_sm70_resource_bounds(self):
        p=dict(sm_count=80,warp_size=32,max_threads_per_sm=2048,max_threads_per_block=1024,shared_bytes_per_block=49152)
        self.assertEqual(sm70_limits(p,100,1000,1600).candidates,6)
        self.assertEqual(sm70_limits(p,100,1000,1300).candidates,3)
        self.assertEqual(sm70_limits(p,100,1000,1200).groups,1)
        self.assertEqual(sm70_limits({},100,1000,1600).groups,1)
        self.assertEqual(sm70_limits(dict(p,warp_size=16),100,1000,1600).groups,1)
    def test_native_pairs(self):
        rs=tuple(replace(r,vectors=r.vectors[:1]) for r in requests())
        with patch.dict("os.environ",{"GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY":"0"}):
            old=ScheduledCPU(self.n);t=old.submit_score_wave(rs)
            expected=tuple(old.consume_score_wave(t,r) for r in rs)
        new=ScheduledCPU(self.n);t=new.submit_score_wave(rs)
        got=tuple(new.consume_score_wave(t,r) for r in rs)
        self.assertEqual(expected,got)
        self.assertEqual(old.scheduled_native_calls,3)
        self.assertEqual(new.scheduled_native_calls,2 if new.wave.limits.groups>1 else 3)
        self.assertEqual(new.wave.report()["observations"]["identity"]["kind"],"real_cpu_host")
    def test_sm70_actual_split(self):
        rs=requests()
        for sm,launches in ((80,1),(4,2),(2,3)):
            ResourceEmulator.sm_count=sm;d=gpu.AdaptiveGPU(b"fake",self.n)
            t=d.submit_score_wave(rs);got=tuple(d.consume_score_wave(t,r) for r in rs)
            if sm==80:expected=got
            else:self.assertEqual(expected,got)
            m=d.close()
            self.assertEqual(m["launches"],launches)
            self.assertEqual(m["score_scheduler"]["observations"]["identity"]["kind"],"emulated_cuda_host")
            self.assertEqual(m["buffer_transaction"]["completed"],launches)
    def test_unknown_gpu_resource_fallback(self):
        with patch.object(gpu,"Device",FrontierEmulator):
            FrontierEmulator.native=self.n;FrontierEmulator.broken=None
            d=gpu.AdaptiveGPU(b"fake",self.n);rs=requests()
            t=d.submit_score_wave(rs)
            for r in rs:d.consume_score_wave(t,r)
            m=d.close();self.assertEqual(m["launches"],3)
            self.assertEqual(m["score_scheduler"]["limits"]["reason"],"unknown_sm70_resources")
    def test_observation_bounds(self):
        o=Observations({"kind":"emulated_cuda_host"})
        r=requests()[:1]
        for i in range(260):o.add(str(i),r,i)
        self.assertEqual(len(o.report()["rows"]),256);self.assertEqual(o.dropped,4)
        with self.assertRaises(RuntimeError):o.add("x",r,-1)
    def test_failure_does_not_replan(self):
        d=gpu.AdaptiveGPU(b"fake",self.n);ResourceEmulator.broken="identity"
        with self.assertRaises(RuntimeError):d.submit_score_wave(requests())
        self.assertEqual(d.d.launches,1);self.assertTrue(d.wave.failed)
        with self.assertRaises(RuntimeError):d.close()

def smoke(lib,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False);raw=fixture(G)*2
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
    runs=[];expected=None
    for mode in ("cpu_reference_policy","cpu_resource","gpu_reference_policy","gpu_resource"):
        n=NativeCPU(lib,G,max_frames=8,qindex=160)
        isgpu=mode.startswith("gpu")
        ResourceEmulator.native=n;ResourceEmulator.broken=None;ResourceEmulator.sm_count=80
        with patch.object(gpu,"Device",ResourceEmulator),patch.dict("os.environ",{
            "GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER":str(int(not isgpu)),
            "GPU_AV1_EXPERIMENTAL_FRONTIER":str(int(isgpu)),
            "GPU_AV1_EXPERIMENTAL_CHILD_WAVES":"1",
            "GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY":str(int(mode.endswith("resource"))),
            "GPU_AV1_EXPERIMENTAL_SERIAL":"0","GPU_AV1_PROFILE_STAGES":"0"}):
            v,y,l,m=execute(raw,(0,),n,motion,b"fake" if isgpu else None,gpu_adaptive=isgpu,**opts)
        if expected is None:expected=(v,y,l)
        need(expected==(v,y,l),"resource policy codec parity")
        if isgpu:need(n.calls["native_ac"]==0,"unexpected CPU AC fallback")
        runs.append(dict(mode=mode,metrics=m))
        # Avoid dumping many workload timing buckets to console.
        w=m["device"]["score_scheduler"] if isgpu else m["score_scheduler"]["wave"]
        print("RUN",mode,json.dumps(dict(waves=w["waves"],groups=w["groups"],candidates=w["candidates"],limits=w["limits"],
            launches=m["device"]["launches"] if isgpu else None,native_calls=m.get("score_scheduler",{}).get("scheduled_native_calls"),
            observations=len(w["observations"]["rows"]) if w["observations"] else 0)),flush=True)
    old,new=(r["metrics"]["score_scheduler"] for r in runs[:2])
    a,b=(r["metrics"]["device"] for r in runs[2:])
    need(old["wave"]["candidates"]==new["wave"]["candidates"]==9319,"same CPU work")
    need(new["scheduled_native_calls"]<=old["scheduled_native_calls"],"native batching bound")
    need(a["launches"]==b["launches"]==2502 and a["ac"]==b["ac"]==9799,"same SM70 work")
    prior=json.loads((Path(__file__).parent/"results/hw-r2-slice03-smoke/report.json").read_text())
    need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"historical exact")
    f=out/"resource.ivf";f.write_bytes(v)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        need(Path(str(f)+"."+suf).read_bytes()==y,"decoder "+exe)
    r=dict(physical_cuda=False,geometry=G,frames=2,qindex=160,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),
           ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),bytes=len(v),runs=runs,dual_decoder_exact=True)
    (out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--motion",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.out:smoke(a.native,a.motion,a.out,a.bin_dir)
    else:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
