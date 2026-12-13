"""Compose the accepted R8 resident pipeline with the existing long GOP executor.

No new scheduler, lease, resource authority or physical budget. The external
admitted owner supplies a pinned template, exact source and composition.
"""
import json,os,subprocess,sys
from pathlib import Path
from contextlib import contextmanager
from functools import partial
from unittest.mock import patch
from schedule_portfolio import need,digest
from stream_output import digest_file
from long_windows import prepare
from capacity_pipeline import policy_from,verify_job,generated_preflight

def policy(comp_pin,threshold):
    comp,old=policy_from(comp_pin["path"],comp_pin["sha256"])
    from wide_pipeline import check_pin
    check_pin(threshold)
    return comp,dict(id=digest(dict(composition=old["id"],threshold=threshold["sha256"],variant="r8_combined_avx2")),
                     packed_sha256=old["packed_sha256"])

def verify_resident(c,job,p):
    """R8-specific replacement for R7 leaf-local overlap receipt ONLY.

    Other inherited worker, source, timing, codec, spool and publication
    checks remain in persistent_handoff.consume. Logical waves belong to
    contextual codec consumption; actual waves belong to resident dispatch.
    """
    need(c.get("r7_capacity_policy")==p and c.get("r8_combined_resident") is True
         and job["lane"]["route"]=="rolling-motion" and job["qindex"]==208
         and c["qindex"]==208 and c["stream_ordered_io"] is True
         and "r7_anchor_cost_overlap" not in c,"R8 policy identity")
    d=c["device"];w=d["score_scheduler"];o=c["ordered_io"];b=c["batch_binding"]
    l=c["r8_resident_lookahead"];s=l["lookahead"];dc=c["r8_dc_prepare"];a=c["native_anchor"]
    n=job["frames"];e=d["frame_epoch"];t=d["buffer_transaction"]
    need(n>=2 and e["published"]==n and e["rolling_inter"]==n-1 and e["last_epoch"]==n-1
         and e["active"] is None and d["context_destroyed"] and not d["cleanup_errors"],"R8 frame retirement")
    need(w["dispatches"]=={"cuda.sm70.resident_source":w["waves"]}
         and w["enqueued"]==w["collected"]==w["waves"]==d["frontier_batches"]==o["queued_downloads"]
         ==t["completed"]==t["generations"] and w["state"]=="ready" and not w["failed"] and not w["outstanding"]
         and t["state"]=="retired" and not t["failed"],"R8 actual device retirement")
    need(w["groups"]==b["groups"]==e["admitted_frontier_groups"]==d["frontier_groups"]
         and w["candidates"]==d["frontier_ac"] and w["peak_groups"]<=9 and w["candidates"]<=18*w["waves"],"R8 actual work")
    need(l["aggregated_windows"]==s["windows"]==510*(n-1)
         and l["aggregated_batches"]==s["physical_batches"]>0
         and l["aggregated_groups"]==s["groups"]>0 and l["aggregated_candidates"]==s["candidates"]>0
         and l["logical_waves"]==s["logical_waves"]==s["consumed_waves"]
         and l["avoided_submissions"]==s["logical_waves"]-s["physical_batches"]>0
         and b["waves"]==w["waves"]+l["avoided_submissions"]
         and 0<s["physical_batches"]<=w["waves"] and 0<s["groups"]<=w["groups"] and 0<s["candidates"]<=w["candidates"],"R8 logical/physical accounting")
    need(dc["variant"]=="avx2" and dc["qindex"]==208 and dc["pairs"]==s["prepared"]==s["prepared_consumed"]
         ==a["packed_inter_calls"]==a["inter_calls"]>0,"R8 exact DC/anchor retirement")
    need(w["prepared_launch"]["launches"]==w["waves"]
         and o["pinned_host_bytes"]==3207384 and o["context_destroyed"] and o["queued_download_bytes"]>0
         and d["partition_motion_gpu"]["integer_strategy"]=="r7_child_reuse","R8 resident provider proof")
    return 3207384

@contextmanager
def worker_scope(job,comp,p,threshold):
    verify_job(job,comp)
    from combined_resident import combined_scope
    import wide_persistent as wp
    original=wp.run
    def run(*args,**kw):
        need(kw["context_info"]=={"job_id":digest(job)} and kw["assets"]==job["assets"]
             and kw["expected_source_sha256"]==job["source_sha256"] and kw["frames"]==job["frames"],"R8 worker binding")
        kw["context_info"]=dict(kw["context_info"],r7_capacity_policy=p,r8_combined_resident=True)
        with combined_scope(packed_pin=comp["packed"],threshold_pin=threshold,variant="avx2"):
            return original(*args,**kw)
    with patch.object(wp,"run",run):yield

def child(job_path,comp_path,comp_sha,threshold_path,threshold_sha):
    from wide_pipeline import worker
    path=Path(job_path);job=json.loads(path.read_text())
    need(os.getppid()==job["parent_pid"],"R8 admitted worker parent")
    threshold=dict(path=threshold_path,sha256=threshold_sha)
    comp,p=policy(dict(path=comp_path,sha256=comp_sha),threshold)
    with worker_scope(job,comp,p,threshold):worker(path)

def prepare_window(template_pin,*,frames,source_sha256,composition_pin):
    if frames!=360:
        return prepare(template_pin,frames=frames,source_sha256=source_sha256,
            affinity=os.sched_getaffinity(0),composition_pin=composition_pin)
    # Reuse the exact original 360-frame placement for the measured
    # capacity comparison. Long window uses the same three-GOP plan.
    from gpu_av1_cli import read_config,check_execution_scope
    m=read_config(template_pin["path"],template_pin["sha256"])
    need(m["frames"]==360 and m["gop"]==120 and m["qindex"]==208
         and m["source_mode"]=="raw" and m["provenance"]=="owner_supplied_nonholdout"
         and m["source_sha256"]==m["normalized_sha256"]==source_sha256,"360-frame source scope")
    _,lineage,placement,_=generated_preflight(m)
    check_execution_scope(m,placement,lineage["gop_placement"])
    return placement,dict(input_lineage=lineage,template_sha256=template_pin["sha256"],formal_authority=False),m

def execute(*,template_pin,frames,source_sha256,source,out,composition_pin,threshold_pin,authorize,decode_timeout=3600):
    """Existing long placement and same-route ready refill; external owner only."""
    need(callable(authorize),"external long-window admission")
    placement,context,m=prepare_window(template_pin,frames=frames,source_sha256=source_sha256,composition_pin=composition_pin)
    comp,p=policy(composition_pin,threshold_pin)
    context.update(r7_capacity_policy=p,r8_combined_resident=True,r7_ready_refill_requested=True)
    need(authorize(placement,context) is True,"external R8 admission")
    import persistent_handoff as handoff
    from wide_pipeline import run
    from wide_pipeline_entry import raw_input
    from codec_aligned import edge_pad
    fields=("qindex","batch_score","entropy_pin","coeff_pin","cost_pin","resident_score","shared_source","compact_prediction","byte_pixels","cpu_projection","motion_trials","anchor_reuse","leaf_reuse","motion_dedup","leaf_metadata","stream_ordered_io","key_rd_scale","inter_rd_scale")
    kw={k:m[k] for k in fields if k in m}
    assets=dict(m["assets"],cubin=comp["cubin"])
    def launch(job_path,log):
        job=json.loads(job_path.read_text());verify_job(job,comp)
        return subprocess.Popen([sys.executable,"-B",str(Path(__file__).resolve()),"--worker",
            str(job_path.resolve()),composition_pin["path"],composition_pin["sha256"],
            threshold_pin["path"],threshold_pin["sha256"]],stdout=log,stderr=subprocess.STDOUT,start_new_session=True,
            env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1",OMP_NUM_THREADS="1",
                R5_D01_DIAGNOSTIC_CPUS=",".join(map(str,sorted(os.sched_getaffinity(0))))))
    original=handoff.consume
    with patch.object(handoff,"verify_resident_anchor",verify_resident),patch.object(handoff,"consume",partial(original,resident_anchor_policy=p)):
        with raw_input(source,frames,source_sha256) as f:
            return run(f,out,frames=frames,plan=placement,assets=assets,context=context,
                pad=lambda shown:edge_pad(shown,(1920,1080)),expected_source_sha256=source_sha256,
                gop=120,gpu_sessions=m["gpu_sessions"],completed_window=1,long_window=frames!=360,ready_refill=True,
                decode_timeout=decode_timeout,launch=launch,**kw)

if __name__=="__main__":
    need(len(sys.argv)==7 and sys.argv[1]=="--worker","admitted worker entry only")
    child(*sys.argv[2:])
