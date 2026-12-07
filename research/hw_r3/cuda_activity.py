"""Extract and account actual Nsight/CUPTI GPU intervals (no CPU inference).

The sanitized archive contains only GPU activities and timing metadata,
not process environment, paths, UUID, command lines or thread IDs.
Use raw SQLite to export; use archived gzip JSONL to recompute metrics.
"""
import argparse,collections,gzip,hashlib,json,sqlite3
from pathlib import Path
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def union(a):
    out=[]
    for s,e in sorted(a):
        if not out or s>out[-1][1]:out.append([s,e])
        else:out[-1][1]=max(out[-1][1],e)
    return out
def duration(a):return sum(e-s for s,e in a)
def intersection(a,b):
    i=j=total=0
    while i<len(a) and j<len(b):
        s,e=a[i];u,v=b[j];total+=max(0,min(e,v)-max(s,u))
        if e<=v:i+=1
        else:j+=1
    return total
def extract(db,out):
    with sqlite3.connect(db) as c:
        start,end,d=c.execute("select startTime,stopTime,duration from ANALYSIS_DETAILS").fetchone()
        assert end-start==d
        device,sm=c.execute("select name,smCount from TARGET_INFO_GPU").fetchone()
        assert device=="Tesla V100-SXM2-16GB" and sm==80
        context=c.execute("select distinct deviceId,contextId from CUPTI_ACTIVITY_KIND_KERNEL").fetchall()
        assert len(context)==1
        for table in ("MEMCPY","MEMSET"):
            assert c.execute("select distinct deviceId,contextId from CUPTI_ACTIVITY_KIND_"+table).fetchall()==context
        api=[dict(name=n,count=k,sum_ns=t) for n,k,t in c.execute("select s.value,count(*),sum(r.end-r.start) from CUPTI_ACTIVITY_KIND_RUNTIME r join StringIds s on s.id=r.nameId group by r.nameId order by s.value")]
        header=dict(schema="hw-r3.cuda-activity.v1",sqlite_sha256=sha(db),start_ns=start,end_ns=end,gpu=device,sm_count=sm,api=api)
        with out.open("wb") as f,gzip.GzipFile(filename="",mode="wb",fileobj=f,mtime=0) as g:
            def write(v):g.write((json.dumps(v,separators=(",",":"),sort_keys=True)+"\n").encode())
            write(header)
            for s,e,n,x,y,z,st,cor in c.execute("select k.start,k.end,s.value,gridX,gridY,gridZ,streamId,correlationId from CUPTI_ACTIVITY_KIND_KERNEL k join StringIds s on s.id=k.shortName order by k.start,k.end,k.correlationId"):
                write(["kernel",s,e,n,x*y*z,st,cor])
            for s,e,k,b,st,cor in c.execute("select start,end,copyKind,bytes,streamId,correlationId from CUPTI_ACTIVITY_KIND_MEMCPY order by start,end,correlationId"):
                write(["copy",s,e,k,b,st,cor])
            for s,e,b,st,cor in c.execute("select start,end,bytes,streamId,correlationId from CUPTI_ACTIVITY_KIND_MEMSET order by start,end,correlationId"):
                write(["set",s,e,b,st,cor])
def analyze(path,report):
    with gzip.open(path,"rt") as f:
        h=json.loads(next(f));assert h["schema"]=="hw-r3.cuda-activity.v1"
        spans=collections.defaultdict(list);kernels=collections.defaultdict(list);copy_bytes=collections.Counter();counts=collections.Counter();grids=collections.Counter();memset_bytes=0
        for line in f:
            row=json.loads(line);kind,s,e=row[:3];assert h["start_ns"]<=s<e<=h["end_ns"]
            counts[kind]+=1;spans[kind].append((s,e))
            if kind=="kernel":kernels[row[3]].append((s,e,row[4]));grids[row[3],row[4]]+=1
            elif kind=="copy":
                assert row[3] in (1,2) and row[4]>0;copy_bytes[row[3]]+=row[4];spans["h2d" if row[3]==1 else "d2h"].append((s,e))
            elif kind=="set":memset_bytes+=row[3]
            else:raise ValueError("activity kind")
    r=json.loads(report.read_text());d=r["metrics"]["device"]
    assert counts["kernel"]==d["launches"] and copy_bytes[1]==d["upload_bytes"] and copy_bytes[2]==d["download_bytes"]
    merged={k:union(v) for k,v in spans.items()}
    busy=union(spans["kernel"]+spans["copy"]+spans["set"]);trace_ns=h["end_ns"]-h["start_ns"]
    details={}
    for name,rows in sorted(kernels.items()):
        details[name]=dict(count=len(rows),sum_ns=sum(e-s for s,e,_ in rows),union_ns=duration(union([(s,e) for s,e,_ in rows])),grid_min=min(x for _,_,x in rows),grid_max=max(x for _,_,x in rows),grid_mean=sum(x for _,_,x in rows)/len(rows),grid_histogram={str(x):v for (n,x),v in sorted(grids.items()) if n==name})
    return dict(schema="hw-r3.cuda-activity-summary.v1",exact_counter_match=True,activity_sha256=sha(path),sqlite_sha256=h["sqlite_sha256"],gpu=h["gpu"],sm_count=h["sm_count"],trace_ns=trace_ns,encoder_wall_ms=r["metrics"]["wall_ms"],counts=dict(counts),union_ns={k:duration(v) for k,v in merged.items()},gpu_activity_union_ns=duration(busy),gpu_activity_trace_pct=100*duration(busy)/trace_ns,kernel_copy_overlap_ns=intersection(merged["kernel"],merged["copy"]),kernel_memset_overlap_ns=intersection(merged["kernel"],merged["set"]),h2d_d2h_overlap_ns=intersection(merged["h2d"],merged["d2h"]),h2d_bytes=copy_bytes[1],d2h_bytes=copy_bytes[2],memset_bytes=memset_bytes,kernels=details,api=h["api"],scope="actual process CUDA activity trace, not SM utilization/occupancy; no CPU scheduling, task identity/disposition or CPU/GPU useful overlap qualification; instrumented timing excluded from baseline")
def main():
    p=argparse.ArgumentParser();p.add_argument("--sqlite",type=Path);p.add_argument("--events",type=Path,required=True);p.add_argument("--report",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    if a.sqlite:extract(a.sqlite,a.events)
    v=analyze(a.events,a.report);a.out.write_text(json.dumps(v,indent=2,sort_keys=True)+"\n")
    print(json.dumps({k:v[k] for k in ("trace_ns","encoder_wall_ms","counts","union_ns","gpu_activity_union_ns","gpu_activity_trace_pct","kernel_copy_overlap_ns","kernel_memset_overlap_ns","h2d_d2h_overlap_ns","h2d_bytes","d2h_bytes","memset_bytes","kernels")},sort_keys=True))
if __name__=="__main__":main()
