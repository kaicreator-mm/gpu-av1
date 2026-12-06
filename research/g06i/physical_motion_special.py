"""A03 isolated physical ABBA of existing motion and prediction variants.

One bounded comparison per GPU invocation; host-only preflight independently
recreates all three exact CPU references without loading CUDA.
ResidentMotion's existing event instrumentation is retained in every arm.
"""
import argparse,ctypes as C,json,math,os,signal,statistics
from pathlib import Path
from unittest.mock import patch
from physical_hw_r2 import FLAGS,gate,git_identity,decoder_identity,decode,need,sha,CAP,DAG,isolated_environment
from encode_cli import NativeCPU,execute,build,bounded_gpu,guard,cuda_source
from physical_frontier_check import idle
from test_hw_r2_integration import changing_frames
from test_cdef import G
from driver import Device,I

HERE=Path(__file__).resolve().parent
CASES={"fixed16-warp":(16,False,"warp"),"fixed32-warp":(32,False,"warp"),
       "batch32-warp":(32,True,"warp"),"batch32-pred":(32,True,"small")}
CONFIG=dict(FLAGS,GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS="1")

def plan(case):
    radius,half,variant=CASES[case]
    candidate=dict(CONFIG)
    candidate["GPU_AV1_EXPERIMENTAL_MOTION_WARP" if variant=="warp" else "GPU_AV1_EXPERIMENTAL_PRED_SMALL"]="1"
    return dict(case=case,radius=radius,half=half,requires_s09_physical=True,
                runs=[dict(arm=a,flags=dict(f)) for a,f in
                      (("reference",CONFIG),("candidate",candidate),("candidate",candidate),("reference",CONFIG))],
                existing_event_instrumentation=True,promotion=False)

def archived(radius,half):
    if half or radius==16:
        r=json.loads((HERE/"results/hw-r2-slice17-physical/motion-lifecycle.json").read_text())
        a=next(x for x in r["runs"] if x["label"]==("batch_half" if half else "fixed") and x["mode"]=="cpu")
        return dict(input_sha256=r["input_sha256"],fractional_blocks=a["fractional_blocks"],
                    **{k:a[k] for k in ("ivf_sha256","recon_sha256","ledger_sha256","bytes")})
    r=json.loads((HERE/"results/hw-r2-slice12-smoke/report.json").read_text())
    a=next(x for x in r["runs"] if x["radius"]==32 and x["mode"]=="cpu")
    # Same four-frame fixture and geometry as slice17.
    raw_hash=json.loads((HERE/"results/hw-r2-slice17-physical/motion-lifecycle.json").read_text())["input_sha256"]
    return dict(input_sha256=raw_hash,fractional_blocks=0,bytes=6681,
                **{k:a[k] for k in ("ivf_sha256","recon_sha256","ledger_sha256")})

def validate(m,p,flags):
    d=m["device"];r=d["reference_residency"];e=r["epoch"]
    need(d["context_destroyed"] and not d["cleanup_errors"] and d["device_plus_scratch"]<=CAP,"resource retirement")
    need(r["managed"] and r["retired"] and r["active"] is None and e["published"]==4 and e["last_epoch"]==3 and e["active"] is None,"managed epochs")
    need(r["source_uploads"]==r["reference_uploads"]==r["consumed_pairs"]==2,"two actual pairs")
    need(d["motion_variant"]==("warp" if flags["GPU_AV1_EXPERIMENTAL_MOTION_WARP"]=="1" else "reference"),"motion selection")
    c=m["codec_operations"]["counts"];need(c["av1.motion.search:cuda.motion"]==2,"actual motion calls")
    need(len(d["batches"])==2 and all(math.isfinite(b[k]) and b[k]>0 for b in d["batches"] for k in ("score_ms","reduce_ms","wall_ms")),"motion timing")
    if p["half"]:
        need(d["prediction_variant"]==("small" if flags["GPU_AV1_EXPERIMENTAL_PRED_SMALL"]=="1" else "reference"),"prediction selection")
        need(c["av1.motion.batch:cuda.batch"]==2 and d["launches"]==18,"batch launch count")
        need(len(d["residual"])==2 and all(len(x["chunks"])==2 and sum(y["lanes"] for y in x["chunks"])==360 and all(math.isfinite(y["prediction_ms"]) and y["prediction_ms"]>0 and y["bytes"]==y["lanes"]*3*4172 for y in x["chunks"]) for x in d["residual"]),"actual prediction/residual chunks")
    else:need(d["launches"]==(4 if p["radius"]==16 else 6) and "residual" not in d,"fixed launches")
    need(math.isfinite(m["wall_ms"]) and m["wall_ms"]>0,"wall time")

def resources(cubin,p):
    # Separate context outside timed encode arms. Actual loaded attributes,
    # never substitute PTX estimates or infer occupancy from these fields.
    names=["score","reduce"] if p["radius"]==16 else ["coarse32","coarse_reduce32","fine32"]
    pairs=[(n,n+"_warp") for n in names]
    if p["half"]:pairs.append(("predict_fractional","predict_fractional_small"))
    d=Device(cubin)
    try:
        need(d.hardware_profile["physical"] and "sm70" in d.hardware_profile["capabilities"],"actual SM70")
        profile=dict(d.hardware_profile);rows={}
        for pair in pairs:
            for name in pair:
                f=d.function(name);row={}
                for k,i in (("max_threads",0),("shared_bytes",1),("local_bytes_per_thread",3),("registers_per_thread",4),("binary_version",6)):
                    v=I();d.func_attr(C.byref(v),i,f);row[k]=v.value
                block=(32 if name.endswith("_warp") else 1) if "reduce" in name else 128
                row["threads"]=block
                need(row["binary_version"]==70 and row["max_threads"]>=block,"loaded kernel")
                row["scratch_bound_per_block"]=d.scratch_bound(f,1,block);rows[name]=row
    finally:
        errors=d.close();need(not errors and d.context_destroyed,"attribute context cleanup")
    return dict(profile=profile,attributes=rows,context_destroyed=True)

def measure(p,runs):
    need([r["arm"] for r in runs]==["reference","candidate","candidate","reference"],"incomplete ABBA")
    def row(a):
        m=a["metrics"];d=m["device"]
        result=dict(wall_ms=m["wall_ms"],score_ms=sum(b["score_ms"] for b in d["batches"]),
                    reduce_ms=sum(b["reduce_ms"] for b in d["batches"]))
        if p["half"]:result["prediction_ms"]=sum(c["prediction_ms"] for b in d["residual"] for c in b["chunks"])
        return result
    values={arm:[row(a) for a in runs if a["arm"]==arm] for arm in ("reference","candidate")}
    medians={arm:{k:statistics.median(x[k] for x in v) for k in v[0]} for arm,v in values.items()}
    return dict(kind="ABBA_existing_events",medians=medians,samples=values,
                both_candidate_runs_faster=max(x["wall_ms"] for x in values["candidate"])<min(x["wall_ms"] for x in values["reference"]),
                promotion=False)

def encode(raw,lib,motion,cubin,p,flags):
    with patch.dict(os.environ,isolated_environment(os.environ,flags),clear=True):
        n=NativeCPU(lib,G,max_frames=8,qindex=176,hardware_mode="reference")
        v,y,l,m=execute(raw,(0,2),n,motion,cubin,rd_zero=True,half=p["half"],radius=p["radius"],batch=bool(cubin) and p["half"])
    need([f["generation"] for f in l["frames"]]==[1,1,2,2],"two GOP generations")
    fraction=sum(any(x%16 for x in b["mv"]) for f in l["frames"] if not f["key"] for b in f["blocks"])
    hashes=dict(input_sha256=sha(raw),bytes=len(v),ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),fractional_blocks=fraction)
    need(hashes==archived(p["radius"],p["half"]),"archived CPU parity")
    if cubin:validate(m,p,flags)
    return v,y,l,dict(metrics=m,**hashes)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--case",choices=CASES);p.add_argument("--host-only",action="store_true");p.add_argument("--dry-plan",action="store_true")
    p.add_argument("--out",type=Path);p.add_argument("--expected-head");p.add_argument("--bin-dir",type=Path);p.add_argument("--decoder-sha256",nargs=2)
    a=p.parse_args()
    if a.dry_plan:
        print(json.dumps(plan(a.case),indent=2));return
    need(a.out and a.expected_head and a.bin_dir and a.decoder_sha256 and (a.host_only or a.case),"explicit pins/case")
    identity=git_identity(a.expected_head);decoders=decoder_identity(a.bin_dir,a.decoder_sha256)
    need(os.sched_getaffinity(0)=={0},"CPU0 affinity")
    plans=[plan(c) for c in ("fixed16-warp","fixed32-warp","batch32-warp")] if a.host_only else [plan(a.case)]
    for q in plans:gate(q,json.loads(DAG.read_text()))
    out=a.out.resolve();scope=None
    try:
        before=None
        if not a.host_only:scope=bounded_gpu();before=idle()
        out.mkdir(parents=True,exist_ok=False)
        with patch.dict(os.environ,isolated_environment(os.environ,CONFIG),clear=True):
            lib,motion,cubin=build(out/"build",not a.host_only,True)
        raw=changing_frames();reports=[]
        for q in plans:
            dest=out/q["case"];dest.mkdir()
            if cubin:idle();attrs=resources(cubin,q)
            else:attrs=None
            runs=[];ref=None
            arms=[dict(arm="cpu",flags=CONFIG)] if a.host_only else q["runs"]
            for arm in arms:
                if cubin:idle()
                v,y,l,result=encode(raw,lib,motion,cubin,q,arm["flags"])
                if ref is None:ref=(v,y,l)
                need(ref==(v,y,l),"same cubin parity")
                runs.append(dict(arm=arm["arm"],flags=arm["flags"],**result))
                print("RUN",q["case"],arm["arm"],len(v),result["fractional_blocks"],result["metrics"]["wall_ms"],flush=True)
            decode(guard,decoders,dest,v,y)
            reports.append(dict(plan=q,resources=attrs,runs=runs,summary=measure(q,runs) if cubin else None))
        need(git_identity(a.expected_head)==identity,"source changed")
        report=dict(schema="hw-r2.a03.v1",source=identity,physical_cuda=bool(cubin),scope=scope,before=before,
                    after=guard.gpu_snapshot(require_idle=False) if cubin else None,geometry=G,frames=4,keys=[0,2],qindex=176,
                    cubin_sha256=sha(cubin) if cubin else None,cuda_source_sha256=sha(cuda_source(True)),decoders=decoders,
                    comparisons=reports,dual_decoder_exact=True,promotion=False)
        tmp=out/"report.json.tmp";tmp.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n");tmp.replace(out/"report.json")
        print("A03_PASS",flush=True)
    finally:
        if scope is not None:signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
