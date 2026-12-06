"""HW-R2 bounded hardware policies and workload-specific observations.

Policy estimates only known ABI working-set bytes, not complete cache usage
or GPU occupancy. Unknown capabilities select a conservative single group.
No measured-cost policy promotion from host emulation.
"""
from dataclasses import dataclass,asdict
from hashlib import sha256
import json,platform,time
from resource_contract import need

@dataclass(frozen=True)
class Limits:
    groups:int
    candidates:int
    reason:str
    workers:int=1
    known_budget_bytes:int|None=None

def cpu_limits(profile,record_bytes):
    # Single native instance owns shared input/output buffers. Parallel
    # native workers require separate instances and are not admitted yet.
    sizes=[]
    for level,kind,size,line,shared in profile.caches:
        if level=="2" and kind in ("Unified","Data"):
            try:
                units={"K":1024,"M":1024**2}
                sizes.append(int(size[:-1])*units[size[-1]])
            except (ValueError,KeyError,IndexError):pass
    if not profile.affinity or not sizes:
        return Limits(1,2,"unknown_cache_reference")
    budget=min(sizes)//4
    # Pairing never exceeds the existing native ABI two-record limit.
    if budget<2*record_bytes:
        return Limits(1,2,"cache_budget_reference",known_budget_bytes=budget)
    return Limits(3,2,"l2_budget_native_pairs",known_budget_bytes=budget)

def sm70_limits(profile,scratch_per_block,allocated,cap):
    if any(type(profile.get(k)) is not int or profile[k]<=0
           for k in ("sm_count","warp_size","max_threads_per_sm","max_threads_per_block","shared_bytes_per_block")):
        return Limits(1,2,"unknown_sm70_resources")
    if profile["warp_size"]!=32 or profile["max_threads_per_block"]<64 or profile["max_threads_per_sm"]<64:
        return Limits(1,2,"ineligible_frontier_resources")
    need(type(scratch_per_block) is int and scratch_per_block>=0 and 0<=allocated<=cap,"SM70 scratch budget")
    # At most one block per SM in this bounded policy. This is NOT an
    # occupancy estimate; register pressure and actual residency need profiling.
    slots=min(6,profile["sm_count"],(cap-allocated)//max(1,scratch_per_block))
    if slots<3:return Limits(1,2,"insufficient_frontier_slots")
    return Limits(3,slots,"sm70_bounded_blocks",known_budget_bytes=cap-allocated)

def fingerprint(profile,artifact,kind,policy_version="hw-r2-s04-v1"):
    return dict(profile=profile,artifact=artifact,kind=kind,policy_version=policy_version,
                python=platform.python_version(),system=platform.system(),release=platform.release())

class Observations:
    """Bounded actual per-workload host elapsed times; never estimates GPU time."""
    def __init__(self,identity):
        self.identity=identity;self.rows={};self.dropped=0
    def add(self,implementation,requests,elapsed):
        need(type(elapsed) is int and elapsed>=0,"observation time")
        key=(implementation,tuple((r.size,len(r.vectors)) for r in requests))
        if key not in self.rows:
            if len(self.rows)>=256:self.dropped+=1;return
            self.rows[key]=[0,0,elapsed,elapsed]
        row=self.rows[key];row[0]+=1;row[1]+=elapsed
        row[2]=min(row[2],elapsed);row[3]=max(row[3],elapsed)
    def report(self):
        return dict(identity=self.identity,metric="dispatch_host_elapsed_ns",dropped=self.dropped,
                    rows=[dict(implementation=k[0],shape=k[1],count=v[0],total_ns=v[1],min_ns=v[2],max_ns=v[3]) for k,v in sorted(self.rows.items())])
