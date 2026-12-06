"""Capture actual codec requests; compare CPU policies by matched ABBA."""
import argparse,json,sys,unittest,subprocess
from pathlib import Path
from unittest.mock import patch
from time import process_time_ns
from encode_cli import NativeCPU,execute,need,sha
from test_cdef import G,fixture,PARAMS
from test_candidate_frontier import requests
from score_scheduler import ScheduledCPU,ScoreWave
from scheduling_policy import cpu_limits,Limits
from cost_policy import CostTable,identity,key,choose_row
import ac_wire as ac
import score_scheduler

class Units(unittest.TestCase):
    def test_measured_margin(self):
        self.assertEqual(choose_row(dict(reference_ns=[100]*8,paired_ns=[80]*8))[0],"cpu_paired")
        self.assertEqual(choose_row(dict(reference_ns=[100]*8,paired_ns=[98]*8))[0],"cpu_reference")
        self.assertEqual(choose_row(dict(reference_ns=[100]*7,paired_ns=[50]*7))[1],"insufficient_samples")
    def test_invalid_samples(self):
        for a,b in (([0]*8,[1]*8),([1]*8,[1]*7),([True]*8,[1]*8),([1]*33,[1]*33)):
            with self.assertRaises(RuntimeError):choose_row(dict(reference_ns=a,paired_ns=b))
    def test_stale_and_unknown(self):
        rs=requests()
        d=dict(identity={"kind":"real_cpu_process"},metric="wave_process_time_ns",protocol="ABBA",
               rows={key(rs):dict(reference_ns=[100]*8,paired_ns=[70]*8)})
        t=CostTable(d,d["identity"]);limits=Limits(3,2,"test")
        self.assertEqual(t.choose(rs,limits)[0],"cpu_paired")
        self.assertEqual(t.choose(rs[:2],limits)[1],"missing_workload_cost")
        self.assertEqual(t.choose(rs,Limits(1,2,"test"))[1],"resource_reference")
        self.assertEqual(CostTable(d,{"kind":"emulated_cuda_host"}).choose(rs,limits)[1],"stale_or_foreign_cost_table")
    def test_actual_selection(self):
        n=NativeCPU(LIB,G,qindex=160);rs=requests()
        s=ScheduledCPU(n);lim=Limits(3,2,"test")
        ident=identity(n)
        d=dict(identity=ident,metric="wave_process_time_ns",protocol="ABBA",
               rows={key(rs):dict(reference_ns=[100]*8,paired_ns=[70]*8)})
        w=ScoreWave("cpu_measured",ac.scan_for,ac.validate_coeff,limits=lim,cost_table=CostTable(d,ident))
        t=w.execute(rs,s._dispatch);actual=tuple(w.consume(t,r) for r in rs)
        t=s.submit_score_wave(rs);expected=tuple(s.consume_score_wave(t,r) for r in rs)
        self.assertEqual(actual,expected)
        self.assertEqual(w.report()["cost_choices"],{"cpu_paired:measured_margin":1})

def smoke(lib,motion,out,bin_dir):
    out.mkdir(parents=True,exist_ok=False);raw=fixture(G)*2
    opts=dict(adaptive=True,adaptive_inter=True,intra_tx=True,tx_select=2,rd_zero=True,deblock_level=32,deblock_chroma=24,deblock_sharpness=2,cdef_params=PARAMS)
    env={"GPU_AV1_EXPERIMENTAL_CPU_SCHEDULER":"1","GPU_AV1_EXPERIMENTAL_CHILD_WAVES":"1",
         "GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY":"0","GPU_AV1_HW_MODE":"reference","GPU_AV1_PROFILE_STAGES":"0"}
    captured={};counts={}
    original=ScheduledCPU.submit_score_wave
    def capture(self,rs):
        if len(rs)>1:
            k=key(rs);counts[k]=counts.get(k,0)+1
            # First four different waves per shape; bounded to real hot workloads.
            if len(captured)<128 or k in captured:
                arr=captured.setdefault(k,[])
                if len(arr)<4 and not any(tuple((r.src,r.pred,r.vectors) for r in old)==tuple((r.src,r.pred,r.vectors) for r in rs) for old in arr):arr.append(rs)
        return original(self,rs)
    n=NativeCPU(lib,G,max_frames=8,qindex=160,hardware_mode="reference")
    with patch.dict("os.environ",env),patch.object(ScheduledCPU,"submit_score_wave",capture):
        expected=execute(raw,(0,),n,motion,**opts)
    print("CAPTURED",len(captured),sum(counts.values()),flush=True)
    limits=cpu_limits(n.hw_profile,(len(n.input)+len(n.output))//2)
    need(limits.groups>1,"calibration CPU pairing unavailable")
    s=ScheduledCPU(n);rows={}
    # Use the 32 most frequent sufficiently represented shapes, four distinct
    # snapshots each. ABBA twice per snapshot => 16 matched measurements.
    selected=sorted((k for k in captured if len(captured[k])==4),key=lambda k:(-counts[k],k))[:32]
    need(bool(selected),"no repeated real workload")
    for k in selected:
        a=[];b=[]
        for rs in captured[k]:
            result=None
            for _ in range(2):
                for p in ("cpu_reference","cpu_paired","cpu_paired","cpu_reference"):
                    w=ScoreWave(p,ac.scan_for,ac.validate_coeff,limits=limits)
                    start=process_time_ns();t=w.execute(rs,s._dispatch)
                    v=tuple(w.consume(t,r) for r in rs);elapsed=process_time_ns()-start
                    if result is None:result=v
                    need(result==v,"calibration exact parity")
                    (a if p=="cpu_reference" else b).append(elapsed)
        rows[k]=dict(reference_ns=a,paired_ns=b,actual_wave_count=counts[k],distinct_snapshots=4)
    document=dict(identity=identity(n),metric="wave_process_time_ns",protocol="ABBA",rows=rows,
                  fixture_sha256=sha(raw),scope="actual codec waves; process time; same native binary; 4 snapshots x 2 ABBA")
    p=out/"cost-table.json";p.write_text(json.dumps(document,indent=2,sort_keys=True)+"\n")
    n2=NativeCPU(lib,G,max_frames=8,qindex=160,hardware_mode="reference")
    with patch.dict("os.environ",dict(env,GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY="1",GPU_AV1_CPU_COST_TABLE=str(p))):
        actual=execute(raw,(0,),n2,motion,**opts)
    need(expected[:3]==actual[:3],"measured scheduler codec parity")
    v,y,l,m=actual;f=out/"measured.ivf";f.write_bytes(v)
    prior=json.loads((Path(__file__).parent/"results/hw-r2-slice04-smoke/report.json").read_text())
    need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"historical exact")
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        run=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(run.returncode==0,(exe,run.stderr.decode(errors="replace")))
        need(Path(str(f)+"."+suf).read_bytes()==y,"decoder "+exe)
    r=dict(physical_cuda=False,geometry=G,frames=2,qindex=160,input_sha256=sha(raw),ivf_sha256=sha(v),
           recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),
           dual_decoder_exact=True,reference=expected[3],measured=m,calibrated_shapes=len(rows),
           paired_shapes=sum(choose_row(r)[0]=="cpu_paired" for r in rows.values()))
    (out/"report.json").write_text(json.dumps(r,indent=2,sort_keys=True)+"\n")
    print("RESULT",json.dumps(dict(shapes=r["calibrated_shapes"],paired_shapes=r["paired_shapes"],
        choices=m["score_scheduler"]["wave"]["cost_choices"],native_before=expected[3]["score_scheduler"]["scheduled_native_calls"],
        native_after=m["score_scheduler"]["scheduled_native_calls"],dual_decoder=True)),flush=True)
if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("--native",type=Path,required=True);p.add_argument("--motion",type=Path);p.add_argument("--out",type=Path);p.add_argument("--bin-dir",type=Path)
    a=p.parse_args()
    if a.out:smoke(a.native,a.motion,a.out,a.bin_dir)
    else:LIB=a.native;unittest.main(argv=[sys.argv[0]],verbosity=2)
