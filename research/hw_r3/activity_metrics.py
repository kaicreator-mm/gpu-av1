"""B01 trace accounting, independent of profiler adapter.

Use correlated intervals on one clock, actual execution not submission.
A trace producer must establish the clock correlation and physical
provenance separately. Fixture PASS never qualifies hardware.
"""
from collections import Counter
from dependency import need

def union(xs):
    out=[]
    for a,b in sorted(xs):
        if out and a<=out[-1][1]:out[-1]=(out[-1][0],max(b,out[-1][1]))
        else:out.append((a,b))
    return out

def duration(xs):return sum(b-a for a,b in union(xs))

def intersection(a,b):
    a=union(a);b=union(b);i=j=total=0
    while i<len(a) and j<len(b):
        x,y=a[i];u,v=b[j]
        total+=max(0,min(y,v)-max(x,u))
        if y<=v:i+=1
        else:j+=1
    return total

def measure(trace):
    need(trace.get("schema")=="hw-r3.activity.v1" and trace.get("clock")=="correlated_monotonic_ns","trace schema/clock")
    start,end=trace["window_ns"];need(type(start) is int and type(end) is int and 0<=start<end,"trace window")
    tasks=trace["tasks"];need(isinstance(tasks,dict) and all(v in ("consumed","discarded") for v in tasks.values()),"task disposition")
    cpu=[];gpu=[];copy=[];useful_cpu=[];useful_gpu=[];useful_copy=[];cores={};traffic=Counter();objects=Counter();discarded=Counter();wait=[]
    seen=set()
    for e in trace["events"]:
        ident=e["id"];need(ident not in seen,"duplicate interval");seen.add(ident)
        a,b=e["start_ns"],e["end_ns"];need(type(a) is int and type(b) is int and start<=a<b<=end,"interval bounds")
        t=e["task"];need(t in tasks,"unattributed task");good=tasks[t]=="consumed"
        k=e["kind"];x=(a,b)
        if k=="cpu_run":
            need(type(e["core"]) is int and e["core"]>=0,"CPU core")
            cpu.append(x);cores.setdefault(e["core"],[]).append(x)
            if good:useful_cpu.append(x)
        elif k=="gpu_kernel":
            gpu.append(x)
            if good:useful_gpu.append(x)
        elif k in ("h2d","d2h"):
            need(type(e["bytes"]) is int and e["bytes"]>0 and isinstance(e["object"],str) and bool(e["object"]),"copy bytes/object")
            copy.append(x);traffic[k]+=e["bytes"];objects[(k,e["object"])]+=e["bytes"]
            if good:useful_copy.append(x)
            else:discarded[k]+=e["bytes"]
        elif k=="wait":wait.append(x)
        else:raise RuntimeError("not a physical activity kind")
    # A single logical core cannot run two task intervals concurrently;
    # reject overlapping execution intervals instead of inflating scaling.
    for xs in cores.values():need(duration(xs)==sum(b-a for a,b in xs),"CPU core overlap")
    return dict(window_ns=end-start,cpu_core_busy_ns=sum(duration(xs) for xs in cores.values()),cpu_union_ns=duration(cpu),gpu_kernel_union_ns=duration(gpu),copy_union_ns=duration(copy),wait_union_ns=duration(wait),useful_cpu_union_ns=duration(useful_cpu),useful_gpu_union_ns=duration(useful_gpu),useful_cpu_gpu_overlap_ns=intersection(useful_cpu,useful_gpu),useful_copy_compute_overlap_ns=intersection(useful_copy,useful_gpu),traffic_bytes=dict(traffic),discarded_traffic_bytes=dict(discarded),object_bytes={f"{k}:{o}":n for (k,o),n in sorted(objects.items())},per_core_busy_ns={str(k):duration(v) for k,v in sorted(cores.items())},scope="accounting only; no physical qualification without calibrated producer, provenance and codec consumer evidence")
