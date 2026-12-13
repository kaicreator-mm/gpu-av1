"""Diagnose retained cgroup-credit boundary; no GPU or re-encode.
Peak is an upper bound, not the memory.current at the failed admission.
"""
import hashlib,json,sys
from pathlib import Path
G=1<<30
M=1<<20
def need(ok,msg):
    if not ok:raise ValueError(msg)
def limits(memory_max,peak,available):
    headroom=max(0,min(available,memory_max-peak))
    return dict(headroom_lower_bound=headroom,one_lane_credit_lower_bound=min(256*M,max(0,headroom-8*G)),three_lane_credit_lower_bound=min(768*M,max(0,headroom-8*G)),one_lane_current_ceiling=memory_max-8*G-256*M,three_lane_current_ceiling=memory_max-8*G-768*M)
def main(path,pin):
    b=Path(path).read_bytes();need(hashlib.sha256(b).hexdigest()==pin,"resource identity")
    r=json.loads(b);need(r["status"]=="HOLD" and r["failure"]=="child failed" and r["exit_code"]==1 and r["step"]["source"]=="Bigora","scope")
    a,z=r["before"],r["after"];need(a["memory_max"]==z["memory_max"]==12*G and z["swap_current"]==0 and r["window"]["swap_in_pages"]==r["window"]["swap_out_pages"]==0 and all(z["events"][k]==a["events"][k] for k in ("high","max","oom","oom_kill")),"resource bounds")
    x=limits(z["memory_max"],z["memory_peak"],r["window"]["min_available_bytes"])
    need(x["one_lane_credit_lower_bound"]<256*M and x["three_lane_credit_lower_bound"]<768*M,"peak crosses admission threshold")
    print(json.dumps(dict(status="CONSISTENT_WITH_CGROUP_HEADROOM_DENIAL_NOT_CAUSAL_PROOF",memory_peak_before=a["memory_peak"],memory_peak_after=z["memory_peak"],host_available_min=r["window"]["min_available_bytes"],**x,exact_failed_snapshot_available=False,repair="fresh per-arm service cgroup, retain 12GiB ceiling and 8GiB reserve; record current/cache/headroom at refusal",formal_authority=False),sort_keys=True))
if __name__=="__main__":main(*sys.argv[1:])
