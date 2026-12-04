#!/usr/bin/env python3
"""Actual adaptive DC/V/H key prediction against unchanged DC-only baseline."""
import argparse,json,subprocess,signal,time,os
from pathlib import Path
from encode_cli import build,execute,NativeCPU,sha,need,guard,bounded_gpu
from test_aligned import texture
import check_wire
G=(640,384)
def source(case,t):
    w,h=G
    if case=="independent":return texture(w,h,t)
    a=bytearray()
    for p in range(3):
        s=2 if p else 1;pw,ph=w//s,h//s
        for y in range(ph):
            for x in range(pw):
                q=x if case=="vertical" else y
                if p:q=(x+y)//2
                a.append(40+((q//(9 if p==0 else 11)*13+t*2+p*19)%150))
    return bytes(a)
def assess(raw,v,y,l,m):
    sse=sum((a-b)**2 for a,b in zip(raw,y));frame=len(raw)//2
    key_sse=sum((a-b)**2 for a,b in zip(raw[:frame],y[:frame]))
    modes=[b.get("y_mode",0) for b in l["frames"][0]["blocks"]]
    return dict(bytes=len(v),sse=sse,key_sse=key_sse,j=sse+1024*len(v),
        modes=[modes.count(i) for i in range(3)],ivf_sha256=sha(v),recon_sha256=sha(y),metrics=m)
def decode(d,name,v,y,l,n,directional,bin_dir):
    f=d/(name+".ivf");f.write_bytes(v)
    rec,fs,lim=check_wire.parse(v,"motion",lambda b:n.candidates([b])[0],G,max_frames=8,directional=directional)
    need(rec==y,"actual parsed reconstruction")
    if directional:need(fs[0]["stats"]["intra_modes"]==[b["y_mode"] for b in l["frames"][0]["blocks"]],"actual mode parity")
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=35)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        out=Path(str(f)+"."+suf).read_bytes()
        if out!=y:print("MISMATCH",name,exe,next((i for i,(a,b) in enumerate(zip(out,y)) if a!=b),None),flush=True)
        need(out==y,"external decoder "+exe)
    return dict(limits=lim,dual_decoder_exact=True)
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--bin-dir",type=Path)
    p.add_argument("--gpu",action="store_true");a=p.parse_args()
    if a.gpu:scope=bounded_gpu();initial=guard.gpu_snapshot()
    else:need(a.bin_dir is not None,"decoder path")
    a.out.mkdir(parents=True,exist_ok=False);lib,motion,cubin=build(a.out/"build",a.gpu,a.gpu)
    n=NativeCPU(lib,G,max_frames=8);rows=[]
    prior=json.loads((Path(__file__).resolve().parent/"results/directional/cpu-report.json").read_text()) if a.gpu else None
    for case in ("vertical","horizontal","independent"):
        raw=source(case,0)+source(case,1);variants={}
        for enabled in ((True,) if a.gpu else (False,True)):
            v,y,l,m=execute(raw,(0,),n,motion,directional=enabled)
            r=assess(raw,v,y,l,m);label="directional" if enabled else "baseline"
            if a.gpu:
                expected=next(x for x in prior["rows"] if x["case"]==case)
                need(expected["input_sha256"]==sha(raw) and all(r[k]==expected["variants"][label][k] for k in ("ivf_sha256","recon_sha256","modes","sse","j")),"prior parity")
                guard.gpu_snapshot()
                g,z,b,gm=execute(raw,(0,),n,motion,cubin,batch=True,directional=True)
                need((g,z,b)==(v,y,l) and gm["device"]["context_destroyed"],"GPU codec parity")
                r["gpu"]=assess(raw,g,z,b,gm)
                (a.out/(case+".ivf")).write_bytes(g);time.sleep(3)
            else:r.update(decode(a.out,case+"-"+label,v,y,l,n,enabled,a.bin_dir))
            variants[label]=r
        rows.append(dict(case=case,input_sha256=sha(raw),variants=variants))
        print("ROW",json.dumps(rows[-1]),flush=True)
    if not a.gpu:need(sum(r["variants"]["directional"]["modes"][1] for r in rows)>0 and sum(r["variants"]["directional"]["modes"][2] for r in rows)>0,"both directional modes required")
    report=dict(rows=rows,scope="actual DC/V/H luma intra, zero angle, chroma DC, fixed SB64, synthetic tests, optional")
    if a.gpu:report.update(initial=initial,after=guard.gpu_snapshot(require_idle=False),resource_scope=scope)
    (a.out/"report.json").write_text(json.dumps(report,indent=2,sort_keys=True)+"\n")
    signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
