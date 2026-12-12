"""One paired SM70 integer-motion kernel diagnostic, no encode/holdout.
Reuses existing shared/project exclusive guard and SQLite reservation pattern.
Each arm is charged before CUDA context creation; no retries or reset.
"""
import argparse,ctypes as C,hashlib,json,sqlite3,subprocess,time
from pathlib import Path
from driver import Device,compile_kernel,I,F
from panel_host import exclusive,gpu_idle,cgroup,check_limits,stable_limits,gpu_sample

def sha(b):return hashlib.sha256(b).hexdigest()
def digest(p):return hashlib.file_digest(p.open("rb"),"sha256").hexdigest()
def need(ok,msg):
    if not ok:raise RuntimeError(msg)

def padded(frame):
    w,h=1920,1080;out=[];offset=0
    for scale in (1,2,2):
        pw,ph=w//scale,h//scale;n=pw*ph;plane=frame[offset:offset+n]
        need(len(plane)==n,"plane extent")
        out.append(plane+plane[-pw:]*(8//scale));offset+=n
    return b"".join(out)

def resource():
    gpu_idle()
    free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True).strip())
    available=int(next(x.split()[1] for x in Path("/proc/meminfo").read_text().splitlines() if x.startswith("MemAvailable:")))*1024
    s=cgroup();check_limits(s,cpus=(0,))
    need(free>=1536 and available>=s["memory_max"]+8*1024**3,"live resource admission")
    return s

def arm(cubin,src,ref,which,state):
    w,h=1920,1088;sb=w//64*(h//64);chunk=32;size=sb*5*12
    child=which=="B";stride=4 if child else 5
    t=time.monotonic_ns()
    with Device(cubin) as d:
        a,b,scratch,out=d.reserve([len(src),len(ref),chunk*stride*289*4,size])
        d.upload(a,src);d.upload(b,ref)
        score=d.function("r7_partition_score_children" if child else "partition_score16")
        reduce=d.function("r7_partition_reduce_children" if child else "partition_reduce16")
        stream=d.stream();begin=d.event();end=d.event()
        peak=gpu_sample(state["path"],(1,1024**3))["bytes"]
        d.record(begin,stream)
        for first in range(0,sb,chunk):
            count=min(chunk,sb-first)
            offset=first if child else 5*first
            d.invoke(score,count*stride*289,128,[a,b,scratch,I(w),I(h),I(offset)],stream)
            d.invoke(reduce,count*5,1,[scratch,out,I(offset)],stream)
        d.record(end,stream);d.event_sync(end)
        ms=F();d.elapsed(C.byref(ms),begin,end)
        raw=d.download(out,size);peak=max(peak,gpu_sample(state["path"],(1,1024**3))["bytes"])
        result=dict(arm=which,output_sha256=sha(raw),bytes=len(raw),regions=sb*5,
                    event_ms=ms.value,launches=d.launches,score_ctas=sb*stride*289,
                    scratch_bytes=chunk*stride*289*4,peak_device_alloc=d.peak,
                    peak_gpu_process_bytes=peak)
    need(d.context_destroyed and not d.cleanup_errors,"context cleanup")
    gpu_idle();stable_limits(state,cgroup(),cpus=(0,))
    result["service_ns"]=time.monotonic_ns()-t;result["released"]=True
    return result,raw

def main():
    p=argparse.ArgumentParser();p.add_argument("--plan",type=Path,required=True);p.add_argument("--pin",required=True);p.add_argument("--source",type=Path,required=True);p.add_argument("--baseline",type=Path,required=True);p.add_argument("--candidate",type=Path,required=True);p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    need(digest(a.plan)==a.pin,"plan identity");plan=json.loads(a.plan.read_text())
    need(plan["order"]==["A","B"] and plan["max_invocations"]==2 and plan["frames"]==[0,1],"plan scope")
    for path,key in ((a.source,"source_sha256"),(a.baseline,"baseline_sha256"),(a.candidate,"candidate_sha256"),(Path(__file__),"runner_sha256")):
        need(digest(path)==plan[key],key)
    a.out.mkdir(parents=True,exist_ok=True)
    frame=1920*1080*3//2
    with a.source.open("rb") as f:ref=padded(f.read(frame));src=padded(f.read(frame))
    # Same module for both arms; no GPU context for NVRTC compile.
    cubin=compile_kernel(b"__device__ static int mag(int x){return x<0?-x:x;}\n"+a.baseline.read_bytes()+b"\n"+a.candidate.read_bytes())
    (a.out/"motion.cubin").write_bytes(cubin)
    db=sqlite3.connect(a.out/"attempts.sqlite",isolation_level=None)
    db.execute("PRAGMA synchronous=FULL")
    db.execute("CREATE TABLE IF NOT EXISTS plan (id INTEGER PRIMARY KEY CHECK(id=1), pin TEXT NOT NULL)")
    db.execute("CREATE TABLE IF NOT EXISTS attempts (ordinal INTEGER PRIMARY KEY, arm TEXT NOT NULL, status TEXT NOT NULL, receipt TEXT)")
    db.execute("INSERT OR IGNORE INTO plan VALUES(1,?)",(a.pin,))
    need(db.execute("SELECT pin FROM plan").fetchone()[0]==a.pin,"ledger plan drift")
    prior=None;results=[]
    with exclusive():
        state=resource()
        for ordinal,which in enumerate(plan["order"]):
            db.execute("BEGIN IMMEDIATE")
            try:
                need(db.execute("SELECT ordinal,arm,status FROM attempts ORDER BY ordinal").fetchall()==[(i,x,"PASS") for i,x in enumerate(plan["order"][:ordinal])],"budget or prior attempt HOLD")
                db.execute("INSERT INTO attempts VALUES(?,?,?,NULL)",(ordinal,which,"STARTED"));db.commit()
            except BaseException:db.rollback();raise
            try:
                r,raw=arm(cubin,src,ref,which,state)
                if prior is not None:need(raw==prior,"output mismatch")
                prior=raw
                r.update(plan_sha256=a.pin,cubin_sha256=sha(cubin),source_frame_sha256=sha(src),reference_frame_sha256=sha(ref),physical_encode=False)
                raw_json=json.dumps(r,sort_keys=True,allow_nan=False).encode()
                (a.out/(which+".json")).write_bytes(raw_json)
                db.execute("UPDATE attempts SET status='PASS',receipt=? WHERE ordinal=?",(sha(raw_json),ordinal));results.append(r)
            except BaseException:
                db.execute("UPDATE attempts SET status='FAIL' WHERE ordinal=?",(ordinal,));raise
        gpu_idle()
    db.close()
    print(json.dumps(dict(status="PAIRED_KERNEL_DIAGNOSTIC",results=results,exact=True,event_speedup=results[0]["event_ms"]/results[1]["event_ms"],formal_authority=False),sort_keys=True),flush=True)
if __name__=="__main__":main()
