#!/usr/bin/env python3
"""V100 integration tests for actual1080 and bounded multi-GOP file stream."""
import argparse,hashlib,json,os,signal,time
from pathlib import Path
from encode_cli import HERE,guard,build,execute,bounded_gpu,need,sha,NativeCPU,PROFILES
from test_1080 import source
from test_aligned import texture
from stream_cli import stream
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--case",choices=("native1080","stream"),required=True)
    p.add_argument("--work-dir",type=Path,required=True);a=p.parse_args()
    scope=bounded_gpu();need(os.sched_getaffinity(0)=={0},"CPU0");initial=guard.gpu_snapshot()
    d=a.work_dir.resolve();d.mkdir(parents=True,exist_ok=False)
    lib,motion,cubin=build(d/"build",True,True)
    if a.case=="native1080":
        geom=(1920,1080);raw=source(0)+source(1)
        prior=json.loads((HERE/"results"/"native1080"/"report.json").read_text())
        need(sha(raw)==prior["input_sha256"],"fixture identity")
        n=NativeCPU(lib,(1920,1088))
        v,y,l,m=execute(raw,(0,),n,motion,cubin,batch=True,visible_geometry=geom)
        need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"native1080 GPU parity")
        need(m["device"]["context_destroyed"] and m["device"]["launches"]==34,"session")
        (d/"native1080.ivf").write_bytes(v)
        report=dict(geometry=geom,frames=2,ivf_sha256=sha(v),recon_sha256=sha(y),bytes=len(v),
            exact=True,metrics=m,level=l["level"])
    else:
        geom=(640,384);n=NativeCPU(lib,geom,max_frames=8)
        src=d/"input.yuv"
        with src.open("wb") as f:
            for i in range(36):f.write(texture(*geom,i))
        report=stream(src,d/"stream",geom,8,n,motion,cubin,True)
        need(report["frames"]==36 and report["groups"]==5,"stream counts")
        need(report["level"]["peak_pool"]<=10 and report["level"]["buffer_waits"]>0,"global buffer scheduling")
        src.unlink()
    report.update(initial=initial,after=guard.gpu_snapshot(require_idle=False),resource_scope=scope,
        source_head=guard.run(["git","-C",str(guard.REPO),"rev-parse","HEAD"]).stdout.strip(),
        source_tree=guard.run(["git","-C",str(guard.REPO),"rev-parse","HEAD^{tree}"]).stdout.strip(),
        native_sha256=sha(lib.read_bytes()),cubin_sha256=sha(cubin))
    (d/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("REPORT",json.dumps({k:report[k] for k in ("geometry","frames","ivf_sha256","recon_sha256","level","after")}),flush=True)
    signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
