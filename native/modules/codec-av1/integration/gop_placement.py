"""Exact coarse GOP placement from the inherited C++ neutral planner.

Costs are caller-supplied conservative service estimates, not measured kernel
costs. The existing resource owner still admits the resulting execution plan.
"""
import ctypes as C
import os
from pathlib import Path
from schedule_portfolio import digest, identity, need
from stream_output import digest_file
from wide_pipeline import ROUTES, stream_groups, long_groups, validate_plan

CAPS = ('snapshot','cpu_lanes','host_bytes','pinned_bytes','device_bytes','scratch_bytes','task_slots','event_slots','gpu_admitted')
LANE = ('cpu','route','host_bytes','pinned_bytes','device_bytes','scratch_bytes','cost_ns')
WINDOW = 8
GOP_DEADLINE_NS=900_000_000_000


def uint(x):
    need(type(x) is int and 0 <= x < 2**64, 'unsigned planner field')
    return x


class NeutralPlacement:
    def __init__(self,path,sha,*,gop=None,gpu_sessions=1):
        path=Path(path)
        need(path.is_absolute() and path.resolve()==path and identity(sha,64) and digest_file(path)==sha,'planner library pin')
        self.path=path;self.sha=sha;self.lib=C.CDLL(str(path))
        abi=self.lib.r5_gop_placement_abi;abi.argtypes=[];abi.restype=C.c_uint
        need(abi()==1,'planner ABI')
        need(gop is None or gop==120,"planner GOP mode")
        need(type(gpu_sessions) is int and (gpu_sessions==1 or gpu_sessions in (2,3) and gop==120),'planner GPU session scope')
        self.gpu_sessions=gpu_sessions
        self.fn=self.lib.r5_gop_placement_triple_long if gpu_sessions==3 else self.lib.r5_gop_placement_dual_long if gpu_sessions==2 else self.lib.r5_gop_placement if gop is None else self.lib.r5_gop_placement_long
        self.fn.argtypes=[C.POINTER(C.c_uint64),C.c_size_t]*4;self.fn.restype=C.c_int
    def window(self,caps,lanes,sizes):
        need(digest_file(self.path)==self.sha,'planner asset drift')
        def arr(values):return (C.c_uint64*len(values))(*values)
        a,b,c=map(arr,(caps,lanes,sizes));out=arr([0]*(3*len(sizes)))
        need(self.fn(a,len(a),b,len(lanes)//9,c,len(c),out,len(out))==0,'neutral planner refused GOP window')
        return [tuple(out[i:i+3]) for i in range(0,len(out),3)]


def generate(frames,lanes,caps,planner,*,cost_source_sha256,affinity=None,gop=None,gpu_sessions=1,resident_anchor=False):
    need(type(resident_anchor) is bool and (not resident_anchor or gop==120 and frames==360 and gpu_sessions in (2,3)),"resident anchor placement scope")
    pinned_per_lane=3207384 if resident_anchor else 3133440
    sizes=stream_groups(frames) if gop is None else long_groups(frames)
    need(gop is None or gop==120 and all(n==120 for n in sizes),"generated full fixed GOP scope")
    affinity=os.sched_getaffinity(0) if affinity is None else affinity
    need(identity(cost_source_sha256,64),'cost provenance pin')
    need(type(caps) is dict and set(caps)==set(CAPS) and type(caps['gpu_admitted']) is bool,'planner resource fields')
    cap_values=[uint(caps[k]) if k!='gpu_admitted' else int(caps[k]) for k in CAPS]
    need(type(lanes) is list and 1<=len(lanes)<=4,'planner lane count')
    flat=[];cpus=set();gpu=0;eligible_indices=[];excluded=[]
    for lane_index,lane in enumerate(lanes):
        need(type(lane) is dict and set(lane)==set(LANE),'planner lane fields')
        cpu=uint(lane['cpu']);route=lane['route'];cost=lane['cost_ns']
        need(cpu in affinity and cpu not in cpus and route in ROUTES,'planner lane identity');cpus.add(cpu);gpu+=route!='rolling-cpu'
        need(type(cost) is list and len(cost)==(1 if gop else 3) and all(0<uint(v) and (gop is not None or v<=GOP_DEADLINE_NS) for v in cost),'conservative GOP costs')
        credits=[uint(lane[k]) for k in LANE[2:6]]
        need(credits[0]>0 and credits[1]<=credits[0] and credits[3]<=credits[2] and (credits[2]>0 if route!='rolling-cpu' else credits[2]==credits[3]==0),'planner lane credits')
        # Over-deadline long-GOP variants remain in the physical inventory and
        # evidence, but must not enter the feasible set of the neutral planner.
        if gop and cost[0]>=GOP_DEADLINE_NS:
            excluded.append(dict(lane=lane_index,route=route,cost_ns=cost[0],reason='conservative_cost_not_below_worker_deadline'))
            continue
        eligible_indices.append(lane_index)
        flat.extend([cpu,ROUTES.index(route),*credits,*(cost*3 if gop else cost)])
    need(type(gpu_sessions) is int and gpu_sessions in (1,2,3) and gpu<=gpu_sessions and (not gpu or caps['gpu_admitted']),'GPU admission')
    if gpu_sessions==2:
        need(gop==120 and frames in (240,360) and len(lanes)==gpu==2 and len(eligible_indices)==2 and all(l['route']=='rolling-motion' and l['device_bytes']==1<<30 and l['pinned_bytes']==pinned_per_lane and l['scratch_bytes']<=1<<27 for l in lanes) and caps['device_bytes']==2<<30 and caps['pinned_bytes']==2*pinned_per_lane and caps['scratch_bytes']<=1<<28 and getattr(planner,'gpu_sessions',None)==2,'dual GPU diagnostic admission')
    if gpu_sessions==3:
        need(gop==120 and frames==360 and len(lanes)==gpu==3 and len(eligible_indices)==3 and all(l['route']=='rolling-motion' and l['device_bytes']==1<<30 and l['pinned_bytes']==pinned_per_lane and l['scratch_bytes']<=1<<27 for l in lanes) and caps['device_bytes']==3<<30 and caps['pinned_bytes']==3*pinned_per_lane and caps['scratch_bytes']<=3<<27 and getattr(planner,'gpu_sessions',None)==3,'triple GPU diagnostic admission')
    need(eligible_indices,'no lane within GOP worker deadline')
    cache={};placements=[];windows=[]
    for first in range(0,len(sizes),WINDOW):
        shape=tuple(sizes[first:first+WINDOW])
        if shape not in cache:
            raw_rows=planner.window(cap_values,flat,list(shape))
            need(all(type(r) is tuple and len(r)==3 and type(r[0]) is int and 0<=r[0]<len(eligible_indices) for r in raw_rows),'planner output binding')
            rows=[(eligible_indices[l],start,end) for l,start,end in raw_rows]
            need(len(rows)==len(shape),'planner output count')
            last={}
            for n,(lane,start,end) in zip(shape,rows,strict=True):
                need(type(lane) is int and 0<=lane<len(lanes) and type(start) is int and type(end) is int and 0<=start<end and end-start==lanes[lane]['cost_ns'][0 if gop else n-2],'planner output binding')
                # GOP tasks are independent, but one physical lane cannot overlap.
                last.setdefault(lane,[]).append((start,end))
            need(all(a[1]<=b[0] for intervals in last.values() for a,b in zip(sorted(intervals),sorted(intervals)[1:])),'planner lane overlap')
            cache[shape]=rows
        rows=cache[shape];placements.extend(l for l,_,_ in rows)
        windows.append(dict(first_gop=first,sizes=list(shape),steps=[dict(lane=l,start_ns=s,end_ns=e) for l,s,e in rows]))
    used=sorted(set(placements));mapping={l:i for i,l in enumerate(used)}
    plan=dict(lanes=[{k:lanes[l][k] for k in ('cpu','route')} for l in used],placements=[mapping[l] for l in placements])
    validate_plan(plan,frames,affinity,gop=gop,gpu_sessions=gpu_sessions)
    receipt=dict(status='NEUTRAL_GOP_PLACEMENT_ESTIMATE',planner_sha256=planner.sha,cost_source_sha256=cost_source_sha256,
        cost_kind='conservative',gop=gop,caps=caps,lane_inventory=lanes,window_size=WINDOW,windows=windows,used_lane_indices=used,
        plan_id=digest(plan),physical_execution=False,formal_authority=False)
    if gpu_sessions>1:receipt['gpu_sessions']=gpu_sessions
    if resident_anchor:receipt['resident_anchor_pinned_per_lane']=pinned_per_lane
    if gop:receipt.update(worker_deadline_ns=GOP_DEADLINE_NS,eligible_lane_indices=eligible_indices,excluded_lanes=excluded)
    return plan,receipt


def execute_generated(*,planner_path,planner_sha256,lanes,caps,cost_source_sha256,authorize,context,**kwargs):
    """Plan first, then submit the exact generated placement to the existing owner.

    Caller supplies already authorized capability inventory. Estimates never
    authorize a GPU lease or actual memory capacity. No placement fallback.
    """
    from wide_pipeline_entry import execute
    planner=NeutralPlacement(planner_path,planner_sha256)
    plan,receipt=generate(kwargs['frames'],lanes,caps,planner,cost_source_sha256=cost_source_sha256)
    return execute(plan=plan,authorize=authorize,context=dict(context,gop_placement=receipt),**kwargs)
