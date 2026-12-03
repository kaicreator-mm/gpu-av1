#!/usr/bin/env python3
"""Bounded standalone H01 actual CPU/GPU comparison, no codec speed claim."""
import argparse,ctypes as C,json,pathlib,sys,time,statistics,struct,os,signal
HERE=pathlib.Path(__file__).resolve().parent
RESEARCH=HERE.parents[1]
sys.path.insert(0,str(HERE.parent/"probes"))
from test_motion import generated,shift,sha,need
sys.path.insert(0,str(RESEARCH/"g06f"/"f03"))
import run_session as guard
from driver import Device,U,I,F,failure_receipt
CAP=128*1024*1024
GEOMS={(192,256),(1280,768),(1920,1088)}

def domain(src,ref,w,h,rad):
    need((w,h) in GEOMS and type(rad) is int and 0<=rad<=16 and rad%2==0,"geometry/radius")
    need(type(src) is bytes and type(ref) is bytes and len(src)==len(ref)==w*h*3//2,"exact byte lengths")
    return w//64*(h//64)
def cpu(fn,src,ref,w,h,rad):
    sb=domain(src,ref,w,h,rad)
    a=C.create_string_buffer(src);b=C.create_string_buffer(ref);out=(C.c_int64*(6*sb))()
    need(fn(a,b,w,h,rad,out)==0,"CPU native failure")
    return bytes(out)
def gpu(cubin,src,ref,w,h,rad):
    sb=domain(src,ref,w,h,rad);grid=sb*(rad+1)**2
    sizes=[len(src),len(ref),grid*8,sb*48]
    need(sum(sizes)<=CAP and grid<=147390,"prospective memory/work cap")
    t=time.perf_counter();d=None;primary=None;cleanup=[];result=None;metrics={}
    try:
        d=Device(cubin);stream=d.stream();s=d.function("score");r=d.function("reduce")
        scratch=max(d.scratch_bound(s,grid,128),d.scratch_bound(r,sb,1))
        d.guard_scratch(scratch,sum(sizes))
        ps=d.reserve(sizes);e=[d.event() for _ in range(3)]
        metrics["open_allocate_ms"]=(time.perf_counter()-t)*1000
        u=time.perf_counter();d.upload(ps[0],src);d.upload(ps[1],ref)
        metrics["upload_ms"]=(time.perf_counter()-u)*1000
        u=time.perf_counter();d.record(e[0],stream)
        d.invoke(s,grid,128,[ps[0],ps[1],ps[2],I(w),I(h),I(rad)],stream)
        d.record(e[1],stream)
        d.invoke(r,sb,1,[ps[2],ps[3],I(rad)],stream)
        d.record(e[2],stream);d.event_sync(e[2])
        metrics["compute_wait_ms"]=(time.perf_counter()-u)*1000
        for name,a,b in [("score_ms",0,1),("reduce_ms",1,2)]:
            x=F();d.elapsed(C.byref(x),e[a],e[b]);metrics[name]=x.value
        u=time.perf_counter();result=d.download(ps[3],sizes[3]);metrics["download_ms"]=(time.perf_counter()-u)*1000
        metrics.update(device_bytes=sum(sizes),scratch_bytes=scratch,device_plus_scratch=sum(sizes)+scratch,pinned_bytes=0,launches=d.launches)
    except BaseException as exc:primary=exc
    u=time.perf_counter()
    if d is not None:
        try:cleanup=d.close()
        except BaseException as exc:cleanup=[str(exc)]
        if not d.context_destroyed:cleanup.append("context destruction unconfirmed")
    metrics["close_ms"]=(time.perf_counter()-u)*1000
    if primary is not None:raise failure_receipt(primary,"motion_search",cleanup,quarantined=d is not None and not d.context_destroyed)
    if cleanup:raise RuntimeError("motion cleanup failure: "+repr(cleanup))
    need(result is not None and len(result)==sizes[3],"missing result")
    metrics["wall_ms"]=(time.perf_counter()-t)*1000
    return result,metrics
def validate(raw,w,h,rad):
    sb=w//64*(h//64);need(len(raw)==sb*48,"result length")
    rows=list(struct.iter_unpack("<6q",raw))
    for i,(z,f,dx,dy,e,c) in enumerate(rows):
        x=i%(w//64)*64;y=i//(w//64)*64
        valid=sum(0<=x+a<=w-64 and 0<=y+b<=h-64 for b in range(-rad,rad+1,2) for a in range(-rad,rad+1,2))
        need(c==valid and 0<=z<=399513600 and f==int(c>1),"count/zero")
        if f:need((dx or dy) and abs(dx)<=rad and abs(dy)<=rad and dx%2==dy%2==0 and 0<=x+dx<=w-64 and 0<=y+dy<=h-64 and 0<=e<=399513600,"nonzero result")
        else:need((dx,dy,e)==(0,0,-1),"missing nonzero sentinel")
    return rows
def main():
    p=argparse.ArgumentParser();p.add_argument("--work-dir",type=pathlib.Path,required=True);a=p.parse_args()
    scope=guard.require_memory_scope();guard.DEADLINE=time.monotonic()+115
    signal.signal(signal.SIGALRM,guard.alarm_expired);signal.setitimer(signal.ITIMER_REAL,115)
    need(os.sched_getaffinity(0)=={0},"CPU0 pinned research process")
    initial=guard.gpu_snapshot()
    d=a.work_dir.resolve();d.mkdir(parents=True,exist_ok=False)
    libpath=d/"top2.so"
    guard.run(["g++","-std=c++17","-O3","-Wall","-Wextra","-Werror","-shared","-fPIC",str(HERE/"top2.cpp"),"-o",str(libpath)],timeout=30)
    lib=C.CDLL(str(libpath));fn=lib.search_top2
    fn.argtypes=[C.c_void_p,C.c_void_p,I,I,I,C.POINTER(C.c_int64)];fn.restype=I
    cubin=guard.compile_kernel((HERE/"search.cu").read_bytes());(d/"search.cubin").write_bytes(cubin)
    rows=[]
    for w,h in sorted(GEOMS):
        ref=generated(w,h);src=shift(ref,w,h,6,-4,3)
        data={"cpu":[],"gpu":[]};expected=None
        for j in range(3):
            for mode in (("cpu","gpu") if j%2==0 else ("gpu","cpu")):
                if mode=="cpu":
                    t=time.perf_counter();out=cpu(fn,src,ref,w,h,16);m={"wall_ms":(time.perf_counter()-t)*1000}
                else:
                    time.sleep(2);before=guard.gpu_snapshot();out,m=gpu(cubin,src,ref,w,h,16)
                    m["before"]=before;m["after"]=guard.gpu_snapshot(require_idle=False)
                vals=validate(out,w,h,16)
                if expected is None:expected=out
                need(out==expected,"all zero and nonzero score/identity/count bytes exact")
                data[mode].append(m)
                print(json.dumps(dict(geometry=[w,h],mode=mode,repeat=j,**m)),flush=True)
        row=dict(geometry=[w,h],blocks=len(vals),valid_candidates=sum(v[5] for v in vals),
            pixel_comparisons=sum(v[5] for v in vals)*6144,zero_sse=sum(v[0] for v in vals),
            best_nonzero_sse=sum(v[4] for v in vals),exact=True,
            source_sha256=sha(src),reference_sha256=sha(ref),output_sha256=sha(expected),
            observations=data,median_ms={k:statistics.median(v["wall_ms"] for v in l) for k,l in data.items()})
        rows.append(row)
    # zero can win while nonzero is retained; radius zero returns none.
    controls=[];w,h=192,256;flat=bytes([128])*(w*h*3//2)
    for rad in (16,0):
        time.sleep(2);guard.gpu_snapshot();c=cpu(fn,flat,flat,w,h,rad);g,m=gpu(cubin,flat,flat,w,h,rad)
        need(c==g,"flat tie/none exact")
        vals=validate(g,w,h,rad)
        need(all(v[0]==0 and (v[4]==0 if rad else v[4]==-1) for v in vals),"flat zero/nonzero")
        controls.append(dict(radius=rad,exact=True,sha256=sha(g),metrics=m))
    for s,r,w,h,rad in [(flat[:-1],flat,192,256,16),(flat,flat,192,256,3)]:
        try:domain(s,r,w,h,rad)
        except RuntimeError:pass
        else:raise AssertionError("invalid domain")
    after=guard.gpu_snapshot(require_idle=False)
    report=dict(schema="gpu-av1-h01-top2-v1",rows=rows,controls=controls,invalid_domain_controls=2,
        source_head=guard.run(["git","-C",str(guard.REPO),"rev-parse","HEAD"]).stdout.strip(),
        source_tree=guard.run(["git","-C",str(guard.REPO),"rev-parse","HEAD^{tree}"]).stdout.strip(),
        cpu_sha256=sha(libpath.read_bytes()),cubin_sha256=sha(cubin),affinity=sorted(os.sched_getaffinity(0)),
        initial=initial,after=after,resource_scope=scope,scope="single-core native CPU vs cold per-search GPU context, same V100 host; isolated search only, not codec speed")
    (d/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(dict(report=str(d/"report.json"),sha256=sha((d/"report.json").read_bytes()))))
    signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
