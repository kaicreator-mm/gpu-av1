#!/usr/bin/env python3
"""Actual CPU/GPU resident search integrated into the 640x384 codec.
Both paths use identical native residual/entropy/reference code.
"""
import argparse,os,pathlib,sys,time,signal,json,hashlib
HERE=pathlib.Path(__file__).resolve().parent
RESEARCH=HERE.parents[1]
sys.path.insert(0,str(RESEARCH/"g06f"/"f03"))
import run_session as guard
sys.path[:0]=[str(HERE.parent/"h03"),str(HERE.parent/"h04")]
import test_motion640 as fixtures
from motion_wire import MotionEncoder
from resident_motion import ResidentMotion
import codec640 as codec
from backend import NativeCPU
def sha(b):return hashlib.sha256(b).hexdigest()
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def run_codec(raw,keys,native,encoder,resident=None):
    start=time.perf_counter()
    try:
        v,y,l=codec.encode(raw,keys,native,inter_encoder=encoder.frame)
    except BaseException as primary:
        if resident is not None:resident.close(primary)
        raise
    # Do not release a complete stream on failed teardown.
    device=resident.close() if resident is not None else None
    return v,y,l,dict(wall_ms=(time.perf_counter()-start)*1000,
        search=encoder.search_metrics,device=device)

def main():
    p=argparse.ArgumentParser();p.add_argument("--work-dir",type=pathlib.Path,required=True);a=p.parse_args()
    scope=guard.require_memory_scope();guard.DEADLINE=time.monotonic()+115
    signal.signal(signal.SIGALRM,guard.alarm_expired);signal.setitimer(signal.ITIMER_REAL,115)
    need(os.sched_getaffinity(0)=={0},"single core CPU comparator")
    initial=guard.gpu_snapshot();d=a.work_dir.resolve();d.mkdir(parents=True,exist_ok=False)
    native_lib=d/"native.so";motion_lib=d/"motion.so"
    t=time.perf_counter()
    guard.run(["g++","-x","c++","-std=c++17","-O3","-fPIC","-shared","-fopenmp",
        str(RESEARCH/"g06e"/"inverse.cu"),str(RESEARCH/"g06g"/"native"/"analysis.cpp"),"-o",str(native_lib)],timeout=35)
    guard.run(["g++","-std=c++17","-O3","-Wall","-Wextra","-Werror","-fPIC","-shared",
        str(HERE/"top2.cpp"),"-o",str(motion_lib)],timeout=25)
    cubin=guard.compile_kernel((HERE/"search.cu").read_bytes());(d/"search.cubin").write_bytes(cubin)
    build_ms=(time.perf_counter()-t)*1000
    n=NativeCPU(native_lib,codec.GEOMETRY)
    raw=fixtures.texture(640,384);ref=codec.codec.ac.encode_frame(raw,0,n,codec.GEOMETRY)[1]
    src=raw+fixtures.shift(ref,640,384,6,-4)+fixtures.shift(ref,640,384,-8,6)
    expected=json.loads((HERE.parent/"h03"/"results"/"motion640"/"report.json").read_text())["rows"]
    rows=[]
    for name,input,keys in [("translation3",src,(0,)),("reset4",src[:2*codec.FRAME]+raw+fixtures.shift(ref,640,384,-6,4),(0,2))]:
        cpu=MotionEncoder(motion_lib)
        v,y,l,ct=run_codec(input,keys,n,cpu)
        old=next(r["variants"]["motion"] for r in expected if r["case"]==name)
        need(sha(v)==old["ivf_sha256"] and sha(y)==old["recon_sha256"],"prior accepted developer motion bytes")
        before=guard.gpu_snapshot();t=time.perf_counter()
        resident=ResidentMotion(cubin,codec.GEOMETRY)
        gpu=MotionEncoder(search_provider=resident)
        gv,gy,gl,gt=run_codec(input,keys,n,gpu,resident)
        gt["wall_ms"]=(time.perf_counter()-t)*1000
        need((gv,gy,gl)==(v,y,l),"actual GPU codec differs")
        for x,z in zip(ct["search"],gt["search"]):
            need(all(x[k]==z[k] for k in ("source_sha256","reference_sha256","output_sha256")),"actual motion result mismatch")
        need(len(ct["search"])==len(gt["search"])==len(input)//codec.FRAME-len(keys),"search count")
        need(gt["device"]["context_destroyed"] and gt["device"]["launches"]==2*len(gt["search"]),"session cleanup or launches")
        after=guard.gpu_snapshot(require_idle=False)
        (d/(name+".ivf")).write_bytes(gv)
        row=dict(case=name,frames=len(input)//codec.FRAME,bytes=len(v),ivf_sha256=sha(v),recon_sha256=sha(y),
            input_sha256=sha(input),exact=True,cpu=ct,gpu=gt,before=before,after=after)
        rows.append(row);print(json.dumps(row),flush=True)
        time.sleep(2)
    report=dict(schema="gpu-av1-resident-motion-codec-v1",rows=rows,initial=initial,after=guard.gpu_snapshot(require_idle=False),
        resource_scope=scope,build_ms=build_ms,native_sha256=sha(native_lib.read_bytes()),motion_sha256=sha(motion_lib.read_bytes()),
        cubin_sha256=sha(cubin),source_head=guard.run(["git","-C",str(guard.REPO),"rev-parse","HEAD"]).stdout.strip(),
        source_tree=guard.run(["git","-C",str(guard.REPO),"rev-parse","HEAD^{tree}"]).stdout.strip(),
        scope="single pair per actual 640x384 sequence, GPU motion search only, same CPU residual analysis/entropy, includes context creation/close; exact previous dual-decoded streams, no population throughput claim")
    (d/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("REPORT",sha((d/"report.json").read_bytes()),flush=True);signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
