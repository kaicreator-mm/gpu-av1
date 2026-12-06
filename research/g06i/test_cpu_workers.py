"""Bounded CPU worker qualification using actual native code."""
import argparse,ctypes as C,json,os,subprocess,sys,unittest
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
from statistics import median
from time import perf_counter_ns,process_time_ns
from encode_cli import NativeCPU,execute,need,sha
from cpu_workers import worker_plan,CPUWorkers
from hwcompute import HardwareProfile
from score_scheduler import ScheduledCPU
from test_candidate_frontier import requests
from test_cdef import G,fixture,PARAMS

ENV={"GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER":"1","GPU_AV1_EXPERIMENTAL_CHILD_WAVES":"1",
     "GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY":"0","GPU_AV1_EXPERIMENTAL_SMT":"1",
     "GPU_AV1_CPU_WORKERS":"2","GPU_AV1_HW_MODE":"reference","GPU_AV1_PROFILE_STAGES":"1"}
class Units(unittest.TestCase):
    def test_topology_and_budget(self):
        p=HardwareProfile("test",(0,1,2),(),topology=((0,"0","0"),(1,"0","0"),(2,"0","1")))
        self.assertEqual(worker_plan(p,3,114728).cpus,(0,2))
        self.assertEqual(worker_plan(p,3,114728,True).cpus,(0,2,1))
        self.assertEqual(worker_plan(replace(p,topology=()),3,114728).cpus,(0,))
        self.assertEqual(worker_plan(p,3,2*1024*1024).cpus,(0,))
        self.assertEqual(worker_plan(p,2,114728,True).cpus,(0,2))
    def test_actual_isolated_worker(self):
        native=NativeCPU(LIB,G,qindex=160)
        self.assertIn(1,native.hw_profile.affinity)
        previous=os.sched_getaffinity(0);os.sched_setaffinity(0,{0})
        try:
            rs=requests();p=worker_plan(native.hw_profile,2,114728,True)
            self.assertEqual(p.cpus,(0,1))
            with patch.dict(os.environ,{"GPU_AV1_CPU_WORKERS":"1"}):
                ref=ScheduledCPU(native);t=ref.submit_score_wave(rs)
                expected=tuple(ref.consume_score_wave(t,r) for r in rs)
            s=ScheduledCPU(native)
            try:
                t=s.submit_score_wave(rs);actual=tuple(s.consume_score_wave(t,r) for r in rs)
                self.assertEqual(actual,expected)
                slot=s.workers.slots[0]
                self.assertIsNot(slot.worker.input,native.input)
                self.assertIsNot(slot.worker.output,native.output)
                self.assertIsNot(slot.worker.calls,native.calls)
                self.assertEqual(slot.worker.calls["native_ac"],2)
                self.assertEqual(s.workers.report()["groups_by_cpu"],{"0":2,"1":1})
            finally:s.close()
            self.assertTrue(s.workers.closed)
        finally:os.sched_setaffinity(0,previous)
    def test_worker_failure_drained(self):
        n=NativeCPU(LIB,G,qindex=160)
        prior=os.sched_getaffinity(0);os.sched_setaffinity(0,{0})
        try:
            s=ScheduledCPU(n)
            # Force actual worker invocation to fail; main group may complete,
            # but wave publishes no results and joins all jobs.
            with patch.object(s.workers.slots[0],"compute",side_effect=RuntimeError("worker injected failure")):
                with self.assertRaisesRegex(RuntimeError,"worker injected failure"):s.submit_score_wave(requests())
            self.assertTrue(s.workers.closed);self.assertTrue(s.wave.failed)
            self.assertEqual(s.wave.pending,())
            with self.assertRaises(RuntimeError):s.submit_score_wave(requests())
        finally:os.sched_setaffinity(0,prior)
    def test_single_worker_fallback(self):
        n=NativeCPU(LIB,G,qindex=160)
        prior=os.sched_getaffinity(0);os.sched_setaffinity(0,{0})
        try:
            # Actual SMT siblings not distinct physical cores.
            with patch.dict(os.environ,{"GPU_AV1_EXPERIMENTAL_SMT":"0"}):
                s=ScheduledCPU(n)
                if len({(p,c) for _,p,c in n.hw_profile.topology})==1:
                    self.assertIsNone(s.workers);self.assertEqual(s.wave.policy,"cpu_reference")
                s.close()
        finally:os.sched_setaffinity(0,prior)
    def test_mismatched_native_affinity(self):
        n=NativeCPU(LIB,G,qindex=160)
        prior=os.sched_getaffinity(0);os.sched_setaffinity(0,{0})
        try:
            with self.assertRaises(RuntimeError):n.score_worker(1)
            w=n.score_worker(0)
            self.assertEqual(w.lib.inverse_native_on_cpu(w.input,w.output,1,1),1)
        finally:os.sched_setaffinity(0,prior)

def smoke(lib,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False);raw=fixture(G)*2
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
    runs=[];expected=None;prior=os.sched_getaffinity(0)
    for count in (1,2,2,1):
        # Construct with actual admitted affinity; reference arm still pins
        # main codec to CPU0 and admits no workers.
        n=NativeCPU(lib,G,max_frames=8,qindex=160,hardware_mode="reference")
        with patch.dict(os.environ,dict(ENV,GPU_AV1_CPU_WORKERS=str(count))):
            if count==1:os.sched_setaffinity(0,{0})
            start=perf_counter_ns();cpu=process_time_ns()
            try:v,y,l,m=execute(raw,(0,),n,motion,**opts)
            finally:os.sched_setaffinity(0,prior)
            elapsed=perf_counter_ns()-start;cpu=process_time_ns()-cpu
        need(os.sched_getaffinity(0)==prior,"affinity restoration")
        if expected is None:expected=(v,y,l)
        need(expected==(v,y,l),"parallel codec parity")
        s=m["score_scheduler"];need(s["wave"]["candidates"]==9319 and s["all_native_calls"]==5583,"same work")
        if count==2:
            need(s["workers"]["closed"] and s["workers"]["worker_groups"]>0 and s["workers"]["peak_pending"]<=1,"actual worker dispatch")
        else:need(s["workers"] is None,"reference no worker")
        runs.append(dict(workers=count,elapsed_ns=elapsed,process_ns=cpu,metrics=m))
        print("RUN",count,elapsed,cpu,json.dumps(s),flush=True)
    prior_report=json.loads((Path(__file__).parent/"results/hw-r2-slice06-smoke/report.json").read_text())
    need((sha(v),sha(y))==(prior_report["ivf_sha256"],prior_report["recon_sha256"]),"historical exact")
    f=out/"workers.ivf";f.write_bytes(v)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        need(Path(str(f)+"."+suf).read_bytes()==y,"decoder "+exe)
    r=dict(physical_cuda=False,geometry=G,frames=2,qindex=160,input_sha256=sha(raw),ivf_sha256=sha(v),
           recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),
           bytes=len(v),runs=runs,dual_decoder_exact=True,
           ratio=median([x["elapsed_ns"] for x in runs if x["workers"]==1])/median([x["elapsed_ns"] for x in runs if x["workers"]==2]))
    (out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
    print("REPORT",r["ratio"],flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--motion",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    with patch.dict("os.environ",ENV):
        if a.out:smoke(a.native,a.motion,a.out,a.bin_dir)
        else:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
