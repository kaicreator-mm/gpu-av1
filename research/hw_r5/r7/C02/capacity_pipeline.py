"""C02 task-local adapter; reuse existing generated placement, worker and sink.
The controller owns physical admission. No standalone parent CLI, no lease or
scheduler replacement. The child is launched only by the admitted parent.
"""
import json,os,subprocess,sys
from contextlib import contextmanager
from pathlib import Path
from functools import partial
from unittest.mock import patch
from schedule_portfolio import need,digest
from stream_output import digest_file

def policy_from(path,sha):
    p=Path(path)
    need(p.is_absolute() and p.resolve()==p and digest_file(p)==sha,"capacity composition pin")
    c=json.loads(p.read_text())
    need(set(c)=={"schema","cubin","packed"} and c["schema"]=="r7.c02.resident-anchor.v1","capacity composition schema")
    from wide_pipeline import check_pin
    for k in ("cubin","packed"):check_pin(c[k])
    return c,dict(id=sha,packed_sha256=c["packed"]["sha256"])

def verify_job(job,c):
    need(job["fixed_gop"]==120 and job["qindex"]==208 and job["lane"]["route"]=="rolling-motion" and
        job["assets"]["cubin"]==c["cubin"] and
        all(job.get(k) is True for k in ("batch_score","resident_score","shared_source","compact_prediction","byte_pixels","motion_trials","anchor_reuse","leaf_reuse","leaf_metadata","stream_ordered_io")) and
        job["cpu_projection"]=="avx2" and job["cost_pin"] is not None and
        job.get("key_rd_scale",1)==job.get("inter_rd_scale",1)==1,"resident capacity job scope")

@contextmanager
def worker_scope(job,c,policy):
    verify_job(job,c)
    import wide_persistent as wp
    from candidate_scope import candidate_scope
    original=wp.run
    def run(*args,**kw):
        need(kw["context_info"]=={"job_id":digest(job)} and kw["assets"]==job["assets"] and
            kw["expected_source_sha256"]==job["source_sha256"] and kw["frames"]==job["frames"],"resident capacity worker binding")
        kw["context_info"]=dict(kw["context_info"],r7_capacity_policy=policy,
            r7_child_motion=True,r7_deferred=True,r7_prepared_launch=True,
            r7_anchor_cost=True,r7_anchor_correlation=True,r7_queued_result=True,
            r7_packed_anchor_sha256=c["packed"]["sha256"])
        with candidate_scope(double_io=False,deferred=True,prepared=True,queued_result=True,
                anchor_cost=True,anchor_correlation=True,child_motion=True,packed_pin=c["packed"]):
            return original(*args,**kw)
    with patch.object(wp,"run",run):yield

def child(job_path,composition,sha):
    import wide_pipeline
    job=json.loads(Path(job_path).read_text());c,policy=policy_from(composition,sha)
    need(os.getppid()==job["parent_pid"],"resident capacity parent")
    with worker_scope(job,c,policy):wide_pipeline.worker(Path(job_path))

def prepare_manifest(base_path,base_sha,out):
    """Derive only the exact pinned footprint from retained same-work plan."""
    from gpu_av1_cli import read_config
    from wide_pipeline import check_pin
    from wide_pipeline import exclusive_json
    m=read_config(base_path,base_sha);spec=m["placement"];n=m["gpu_sessions"]
    need(m["frames"]==360 and m["gop"]==120 and m["qindex"]==208 and n in (2,3),"capacity manifest extent")
    check_pin(spec["costs"]);costs=json.loads(Path(spec["costs"]["path"]).read_text())
    need(len(costs["lanes"])==n and all(l["pinned_bytes"]==3133440 for l in costs["lanes"]) and spec["caps"]["pinned_bytes"]==n*3133440,"retained placement footprint")
    for lane in costs["lanes"]:lane["pinned_bytes"]=3207384
    out=Path(out).resolve();cost_path=out.with_suffix(".costs.json")
    exclusive_json(cost_path,costs)
    spec["costs"]=dict(path=str(cost_path),sha256=digest_file(cost_path))
    spec["caps"]["pinned_bytes"]=n*3207384
    exclusive_json(out,m)
    return digest_file(out)

def generated_preflight(m):
    import gop_placement
    from gpu_av1_cli import preflight
    with patch.object(gop_placement,"generate",partial(gop_placement.generate,resident_anchor=True)):
        result=preflight(m)
    receipt=result[1]["gop_placement"];n=m["gpu_sessions"]
    need(receipt["resident_anchor_pinned_per_lane"]==3207384 and
        receipt["caps"]["pinned_bytes"]==n*3207384,"actual capacity credit binding")
    return result

def execute(manifest,manifest_sha,composition,composition_sha,output,*,authorize):
    """Same 360 frames, three closed GOPs, fixed generated two/three lanes."""
    need(callable(authorize) and authorize(manifest_sha,composition_sha) is True,"external C02 admission")
    from gpu_av1_cli import read_config,check_execution_scope
    from wide_pipeline import run
    from wide_pipeline_entry import raw_input
    import persistent_handoff as handoff
    import encode_cli
    from codec_aligned import edge_pad
    c,policy=policy_from(composition,composition_sha)
    m=read_config(manifest,manifest_sha)
    need(m["schema"]=="gpu-av1.d01.cli.generated.v1" and m["frames"]==360 and
        m["gop"]==120 and m["qindex"]==208 and m["gpu_sessions"] in (2,3) and
        m["source_mode"]=="raw" and m["provenance"]=="owner_supplied_nonholdout","capacity panel scope")
    source,lineage,plan,strategy=generated_preflight(m)
    check_execution_scope(m,plan,lineage["gop_placement"])
    assets=dict(m["assets"],cubin=c["cubin"])
    def launch(job_path,log):
        job=json.loads(job_path.read_text());verify_job(job,c)
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1",OMP_NUM_THREADS="1")
        return subprocess.Popen([sys.executable,"-B",str(Path(__file__).resolve()),"--worker",str(job_path.resolve()),str(composition),composition_sha],stdout=log,stderr=subprocess.STDOUT,start_new_session=True,env=env)
    original=handoff.consume
    fields=("qindex","gop","batch_score","entropy_pin","cost_pin","resident_score","shared_source","compact_prediction","byte_pixels","cpu_projection","motion_trials","anchor_reuse","leaf_reuse","leaf_metadata","stream_ordered_io","gpu_sessions")
    with raw_input(source,m["frames"],m["source_sha256"]) as f:
        with patch.object(handoff,"consume",partial(original,resident_anchor_policy=policy)):
            return run(f,output,frames=m["frames"],plan=plan,assets=assets,
                context=dict(input_lineage=lineage,r7_capacity_policy=policy,manifest_sha256=manifest_sha,cli_manifest_id=digest(m),formal_authority=False),
                pad=lambda raw:edge_pad(raw,(1920,1080)),expected_source_sha256=m["normalized_sha256"],launch=launch,**{k:m[k] for k in fields})

if __name__=="__main__":
    need(len(sys.argv)==5 and sys.argv[1]=="--worker","admitted worker entry only")
    child(*sys.argv[2:])
