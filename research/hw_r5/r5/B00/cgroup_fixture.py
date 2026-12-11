"""B00 cgroup-v2 bounded CPU fixture; NOT a formal real-matrix runner."""
import json
import os
from pathlib import Path
from fixture_runner import run_fixture
from benchmark_core import need,sha256

LIMIT=2<<30
TASKS=128

def read_cgroup(root):
    root=Path(root)
    def num(name):return int((root/name).read_text().strip())
    events={}
    for line in (root/"memory.events").read_text().splitlines():
        k,v=line.split();need(k not in events,"duplicate event");events[k]=int(v)
    return dict(memory_max=num("memory.max"),swap_max=num("memory.swap.max"),
                memory_current=num("memory.current"),memory_peak=num("memory.peak"),
                swap_current=num("memory.swap.current"),pids_max=num("pids.max"),
                events=events,affinity=sorted(os.sched_getaffinity(0)))

def check(s):
    need(0<s["memory_max"]<=LIMIT and s["swap_max"]==0,"memory/swap hard limits")
    need(0<=s["memory_current"]<=s["memory_peak"]<=s["memory_max"],"memory peak")
    need(s["swap_current"]==0,"swap charge")
    need(0<s["pids_max"]<=TASKS and len(s["affinity"])==2,"task/CPU limits")
    for k in ("max","oom","oom_kill"):
        need(s["events"][k]==0,"memory limit event "+k)

def run(out):
    line=Path("/proc/self/cgroup").read_text().strip()
    need(line.startswith("0::/") and line.endswith(".service"),"dedicated cgroup-v2 service required")
    group=Path("/sys/fs/cgroup")/line[4:]
    before=read_cgroup(group);check(before)
    out=Path(out)
    r=run_fixture(out)
    after=read_cgroup(group);check(after)
    need(all(before[k]==after[k] for k in ("memory_max","swap_max","pids_max","affinity")),"cgroup drift")
    receipt=dict(status="CGROUP_FIXTURE_ONLY",formal_authority=False,product_qualified=False,
                 before=before,after=after,fixture_receipt_sha256=sha256(out/"fixture-integration-receipt.json"))
    with (out/"cgroup-receipt.json").open("x") as f:json.dump(receipt,f,indent=2,sort_keys=True)
    return receipt

if __name__=="__main__":
    import sys
    need(len(sys.argv)==3 and sys.argv[1]=="--fixture-only","fixture-only CLI")
    print(json.dumps(run(sys.argv[2]),sort_keys=True))
