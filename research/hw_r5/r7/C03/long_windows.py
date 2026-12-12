"""Explicit bounded long-video candidate entry; never a lease or CLI authority.

Compose 360-frame native-planner placements; the existing executor owns
workers, fixed closed GOPs, frame lineage and final dual-decoder sealing.
"""
import json,os
from pathlib import Path
from contextlib import ExitStack
from functools import partial
from unittest.mock import patch
import subprocess,sys
from schedule_portfolio import need,digest,identity
from stream_output import digest_file
from gop_placement import NeutralPlacement,generate
from wide_pipeline import validate_plan,validate_long_binding,run
from wide_pipeline_entry import raw_input

def pinned(pin):
    need(type(pin) is dict and set(pin)=={"path","sha256"} and identity(pin["sha256"],64),"long window asset pin")
    path=Path(pin["path"])
    need(path.is_absolute() and path.resolve()==path and digest_file(path)==pin["sha256"],"long window asset drift")
    return json.loads(path.read_text())

def prepare(template_pin,*,frames,source_sha256,affinity,composition_pin=None):
    need(type(frames) is int and frames in (720,1080) and identity(source_sha256,64),"long source extent")
    m=pinned(template_pin);n=m["gpu_sessions"]
    need(m["schema"]=="gpu-av1.d01.cli.generated.v1" and m["provenance"]=="owner_supplied_nonholdout"
         and m["source_mode"]=="raw" and m["frames"]==360 and m["gop"]==120 and n in (2,3)
         and all(m[k] is True for k in ("batch_score","resident_score","motion_trials","stream_ordered_io")),"long template scope")
    spec=m["placement"];cost=pinned(spec["costs"])
    need(cost["schema"]=="gpu-av1.d01.conservative-long-lanes.v1","long cost scope")
    pin=spec["planner"];planner=NeutralPlacement(pin["path"],pin["sha256"],gop=120,gpu_sessions=n)
    options={}
    policy=None
    if composition_pin is not None:
        from capacity_pipeline import policy_from
        need(type(composition_pin) is dict and set(composition_pin)=={"path","sha256"},"long composition pin")
        _,policy=policy_from(composition_pin["path"],composition_pin["sha256"])
        need(m["qindex"]==208 and spec["caps"]["pinned_bytes"]==n*3207384 and
             len(cost["lanes"])==n and all(l["pinned_bytes"]==3207384 for l in cost["lanes"]),"long resident anchor credits")
        options["resident_anchor"]=True
    plan,estimate=generate(360,cost["lanes"],spec["caps"],planner,cost_source_sha256=spec["costs"]["sha256"],affinity=affinity,gop=120,gpu_sessions=n,**options)
    if policy is not None:
        need(estimate["resident_anchor_pinned_per_lane"]==3207384,"long resident anchor planner binding")
    # Reuse the exact native placement for every equal-sized window.
    # No speculative content costs or adaptive reassignment.
    combined=dict(lanes=plan["lanes"],placements=plan["placements"]*(frames//360))
    receipt=dict(frames=frames,source_sha256=source_sha256,plan_id=digest(combined),gpu_sessions=n,
                 windows=[dict(first_frame=i*360,first_gop=i*3,frames=360,plan_id=digest(plan)) for i in range(frames//360)],formal_authority=False)
    validate_plan(combined,frames,affinity,gop=120,gpu_sessions=n,long_window=True)
    context=dict(r7_long_window=receipt,input_lineage=dict(gop_placement=estimate),template_sha256=template_pin["sha256"],formal_authority=False)
    if policy is not None:context["r7_capacity_policy"]=policy
    validate_long_binding(combined,frames,source_sha256,context,n)
    return combined,context,m

def execute(*,template_pin,frames,source_sha256,source,out,authorize,decode_timeout=3600,ready_refill=False,composition_pin=None):
    # The caller is the pre-existing admitted service owner; this function
    # does not acquire a lease, reserve a budget or grant physical authority.
    need(callable(authorize) and type(ready_refill) is bool,"external long window admission")
    plan,context,m=prepare(template_pin,frames=frames,source_sha256=source_sha256,affinity=os.sched_getaffinity(0),composition_pin=composition_pin)
    if ready_refill:context['r7_ready_refill_requested']=True
    need(authorize(plan,context) is True,"external long window admission")
    from codec_aligned import edge_pad
    fields=("qindex","batch_score","entropy_pin","coeff_pin","cost_pin","resident_score","shared_source","compact_prediction","byte_pixels","cpu_projection","motion_trials","anchor_reuse","leaf_reuse","motion_dedup","leaf_metadata","stream_ordered_io","key_rd_scale","inter_rd_scale")
    kw={k:m[k] for k in fields if k in m}
    assets=m["assets"]
    with ExitStack() as stack:
        if composition_pin is not None:
            import capacity_pipeline as capacity
            import persistent_handoff as handoff
            comp,policy=capacity.policy_from(composition_pin["path"],composition_pin["sha256"])
            need(policy==context["r7_capacity_policy"],"long composition drift")
            assets=dict(assets,cubin=comp["cubin"])
            def launch(job_path,log):
                job=json.loads(Path(job_path).read_text())
                capacity.verify_job(job,comp)
                return subprocess.Popen([sys.executable,"-B",str(Path(capacity.__file__).resolve()),"--worker",
                    str(job_path.resolve()),composition_pin["path"],composition_pin["sha256"]],
                    stdout=log,stderr=subprocess.STDOUT,start_new_session=True,
                    env=dict(os.environ,PYTHONDONTWRITEBYTECODE="1",OMP_NUM_THREADS="1"))
            kw["launch"]=launch
            stack.enter_context(patch.object(handoff,"consume",partial(handoff.consume,resident_anchor_policy=policy)))
        f=stack.enter_context(raw_input(source,frames,source_sha256))
        return run(f,out,frames=frames,plan=plan,assets=assets,context=context,
                   pad=lambda shown:edge_pad(shown,(1920,1080)),expected_source_sha256=source_sha256,
                   gop=120,gpu_sessions=m["gpu_sessions"],completed_window=1,long_window=True,
                   decode_timeout=decode_timeout,ready_refill=ready_refill,**kw)
