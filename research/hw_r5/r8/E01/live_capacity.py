"""Reuse measured capacity selection and native long-window planner.

Read-only planning, not a lease, service launcher or qualification. No
rescheduling per block. Existing PanelHost remains the execution owner.
"""
import argparse,json,os,subprocess,time
from pathlib import Path
from capacity_choice import observation,select
from long_windows import prepare,pinned
from schedule_portfolio import need,digest

GIB=1<<30
def snapshot():
    # A single bounded probe at the window boundary, never per task.
    a=time.monotonic_ns()
    def query(*args):
        return subprocess.check_output(["nvidia-smi",*args,"--format=csv,noheader,nounits"],text=True,timeout=10).strip()
    free=query("--query-gpu=memory.free")
    apps=query("--query-compute-apps=pid")
    need(free.isdecimal() and all(v.strip().isdecimal() for v in apps.splitlines()),"single GPU snapshot")
    fields=dict((k,int(v.strip().split()[0])*1024) for k,v in (line.split(":",1) for line in Path("/proc/meminfo").read_text().splitlines()) if k=="MemAvailable")
    cpus=sorted(os.sched_getaffinity(0))
    return dict(idle=not apps,free_device=int(free)*1048576,available_host=fields["MemAvailable"],cpu_ids=cpus,probe_ns=time.monotonic_ns()-a)

def plan(rows,templates,composition,*,frames,source_sha256,live):
    need({r["sessions"] for r in rows}=={2,3} and set(templates)=={2,3},"bounded measured pair only")
    need(type(live["idle"]) is bool and all(type(live[k]) is int and live[k]>=0 for k in ("free_device","available_host")),"live snapshot")
    cpus=live["cpu_ids"]
    need(type(cpus) is list and cpus==sorted(set(cpus)) and all(type(c) is int and c>=0 for c in cpus),"CPU affinity")
    if not live["idle"]:
        return dict(status="HOLD",reason="foreign GPU work",dispatch_authority=False,formal_authority=False)
    # Historical measured costs rank only the two already measured counts.
    # The actual successor footprint, not the old pinned byte estimate,
    # controls whether that count is even eligible.
    eligible=[];prepared={};lane_cpus={}
    for row in rows:
        n=row["sessions"];m=pinned(templates[n]);caps=m["placement"]["caps"]
        need(m["gpu_sessions"]==n and m["frames"]==360 and m["qindex"]==208 and m["gop"]==120
             and {k:v for k,v in m.items() if k not in ("gpu_sessions","placement")}=={k:v for k,v in row["scope"].items() if k!="composition_sha256"}
             and row["scope"]["composition_sha256"] is None,"historical source/strategy scope")
        need(caps["pinned_bytes"]==n*3207384 and all(caps[k]==v for k,v in row["caps"].items() if k!="pinned_bytes"),"corrected inherited credits")
        cost=pinned(m["placement"]["costs"]);ids=sorted(l["cpu"] for l in cost["lanes"])
        need(ids==list(range(n)),"inherited fixed affinity scope")
        if (not set(ids)<=set(cpus) or caps["host_bytes"]>min(48*GIB,max(0,live["available_host"]-8*GIB))
            or caps["device_bytes"]+caps["scratch_bytes"]>min(14*GIB,max(0,live["free_device"]-GIB))
            or caps["pinned_bytes"]>GIB):continue
        p,c,_=prepare(templates[n],frames=frames,source_sha256=source_sha256,affinity=set(ids),composition_pin=composition)
        need(c["input_lineage"]["gop_placement"]["caps"]==caps,"native placement credit binding")
        eligible.append(n);prepared[n]=(p,c);lane_cpus[n]=ids
    if not eligible:return dict(status="HOLD",reason="insufficient live credits",dispatch_authority=False,formal_authority=False)
    # Use unchanged historical selector with corrected caps, preserving all
    # comparable work checks. Do not fabricate a measured result for R8.
    adjusted=[dict(r,caps=pinned(templates[r["sessions"]])["placement"]["caps"]) for r in rows]
    choice=select(adjusted,idle=True,available_host=live["available_host"],free_device=live["free_device"],cpu_lanes=max(eligible),baseline_sessions=2)
    n=choice["sessions"];need(n in eligible,"selector/plan disagreement")
    p,c=prepared[n]
    need(len(p["lanes"])==n and len({l["route"] for l in p["lanes"]})==1,"homogeneous ready refill")
    return dict(status="HISTORICAL_ADVISORY_PLAN",choice=choice,plan=p,plan_id=digest(p),context=c,
                affinity=lane_cpus[n],ready_refill=True,completed_window=1,peak_running=n,peak_spooled=n+1,
                guard_recheck_required=True,qualification_required=True,dispatch_authority=False,formal_authority=False,default_promotion=False)

def load_inputs(history,successor):
    h=Path(history);m=h/"a01-runtime-g1/current-manifests";r=h/"a01-physical-g1";s=Path(successor)
    rows=[observation(m/"BBB360-A.json","bf9aeb999da16c8ad62446cd979ff3b0593b05601c35ed892f7a18b9a8e4bcff",r/"BBB360-04-A/receipt.json","36104300c5fc1029deacd2727a5a5f1e6a461e471ec8661c06377c90b178d972"),
          observation(m/"BBB360-B.json","1db4f281678aaff840001307421c8b5e2d180d2de04ab8c7ecc95c61f146cfac",r/"BBB360-03-B/receipt.json","ad0939825d064ed547dff4e930300230f046ccee2fdc8f9a8063c0c54260f9d2")]
    def pin(name,h):return dict(path=str((s/name).resolve()),sha256=h)
    return rows,{2:pin("BBB360-A.json","cbe5111dad8d0eb5c9622b603e2146d83098ca7e42ce162d3710d1affeeb68f4"),
                 3:pin("BBB360-B.json","5e7d4ab5097276c5da03090ebc9a1afb17b88b02db7f14ad0bd63d80dc86bb76")},pin("composition.json","b5caec5deb9c0fd525cc854e462e5d9c5f6a3897de97e9f8ca9b9707db3049b7")

if __name__=="__main__":
    p=argparse.ArgumentParser()
    for k in ("history","successor","source-sha256"):p.add_argument("--"+k,required=True)
    p.add_argument("--frames",type=int,choices=(720,1080),required=True)
    a=p.parse_args()
    live=snapshot();result=plan(*load_inputs(a.history,a.successor),frames=a.frames,source_sha256=a.source_sha256,live=live)
    print(json.dumps(dict(snapshot=live,result=result),sort_keys=True),flush=True)
