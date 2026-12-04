#!/usr/bin/env python3
"""Measured weak-change feedback: actual skip/zero residual rate-distortion."""
import argparse,json,subprocess,signal,time
from pathlib import Path
from encode_cli import build,execute,NativeCPU,sha,need,guard,bounded_gpu
from test_aligned import texture
from test_hier32 import decode
from codec_aligned import codec
G=(640,384)
def cases(n):
    raw=texture(*G,0);ref=codec.ac.encode_frame(raw,0,n,G)[1]
    for name,second in (
        ("near1",bytes(min(255,v+1) for v in ref)),
        ("near4",bytes(min(255,v+4) for v in ref)),
        ("localized",bytes(min(255,v+int((i%640)<80)) for i,v in enumerate(ref))),
        ("independent_motion",texture(*G,1))):
        yield name,raw+second
def assess(raw,v,y,l,m):
    f=l["frames"][1];sse=sum((a-b)**2 for a,b in zip(raw,y))
    return dict(bytes=len(v),sse=sse,j=sse+1024*len(v),skip=sum(b["skip"] for b in f["blocks"]),
        zero_planes=sum(not p["nonzero"] for b in f["blocks"] for p in b["planes"]),
        ivf_sha256=sha(v),recon_sha256=sha(y),metrics=m)
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--bin-dir",type=Path)
    p.add_argument("--gpu",action="store_true");a=p.parse_args()
    if a.gpu:scope=bounded_gpu();initial=guard.gpu_snapshot()
    else:need(a.bin_dir is not None,"decoders")
    a.out.mkdir(parents=True,exist_ok=False);lib,motion,cubin=build(a.out/"build",a.gpu,a.gpu)
    n=NativeCPU(lib,G,max_frames=8);rows=[]
    prior=json.loads((Path(__file__).resolve().parent/"results/rd-zero/cpu-report.json").read_text()) if a.gpu else None
    for name,raw in cases(n):
        if a.gpu and name not in ("near1","independent_motion"):continue
        row=dict(case=name,input_sha256=sha(raw),variants={})
        for enabled in ((True,) if a.gpu else (False,True)):
            v,y,l,m=execute(raw,(0,),n,motion,rd_zero=enabled)
            result=assess(raw,v,y,l,m);label="zero" if enabled else "baseline"
            if not a.gpu:result.update(decode(a.out,name+"-"+label,v,y,n,16,a.bin_dir))
            else:
                expected=next(x for x in prior["rows"] if x["case"]==name)
                need(expected["input_sha256"]==sha(raw) and all(result[k]==expected["variants"]["zero"][k] for k in ("ivf_sha256","recon_sha256","j","skip","zero_planes")),"prior CPU parity")
                guard.gpu_snapshot()
                g,z,gl,gm=execute(raw,(0,),n,motion,cubin,batch=True,rd_zero=True)
                need((g,z,gl)==(v,y,l),"GPU full parity")
                need(gm["device"]["context_destroyed"],"GPU cleanup")
                result["gpu"]=assess(raw,g,z,gl,gm)
                (a.out/(name+".ivf")).write_bytes(g)
                time.sleep(3)
            row["variants"][label]=result
        rows.append(row)
        print("ROW",json.dumps(row),flush=True)
    report=dict(rows=rows,scope="fixed Q128 and lambda128, controlled synthetic feedback; actual full wire and distortion; optional zero residual, no general quality claim")
    if a.gpu:report.update(initial=initial,after=guard.gpu_snapshot(require_idle=False),resource_scope=scope)
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
