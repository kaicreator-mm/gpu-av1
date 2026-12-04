#!/usr/bin/env python3
"""Actual wide-motion wire, scoped RD comparison and V100 exactness."""
import argparse,json,os,signal,subprocess,time,struct
from pathlib import Path
from encode_cli import build,execute,NativeCPU,sha,need,guard,bounded_gpu
from test_aligned import texture
from codec_aligned import codec
import check_wire
G=(640,384);FRAME=640*384*3//2
def shift(raw,dx,dy):
    off=0;out=bytearray()
    for s in (1,2,2):
        w,h=640//s,384//s
        for y in range(h):
            yy=max(0,min(h-1,y+dy//s))
            out.extend(raw[off+yy*w+max(0,min(w-1,x+dx//s))] for x in range(w))
        off+=w*h
    return bytes(out)
def source(native):
    # Deliberately use reconstructed texture for controlled large translations.
    # Real independent video quality remains a separate benchmark.
    raw=texture(*G,0)
    ref=codec.ac.encode_frame(raw,0,native,G)[1]
    return raw+shift(ref,28,-24)+shift(ref,2,4)
def assess(raw,v,y,l,m,radius):
    sse=sum((a-b)**2 for a,b in zip(raw,y))
    vectors=[b["mv"] for f in l["frames"] if not f["key"] for b in f["blocks"] if b["mode"]=="NEWMV"]
    return dict(radius=radius,bytes=len(v),sse=sse,j=sse+1024*len(v),
        nonzero=len(vectors),wide=sum(max(map(abs,v))>128 for v in vectors),
        max_motion=max((max(map(abs,v))//8 for v in vectors),default=0),
        ivf_sha256=sha(v),recon_sha256=sha(y),metrics=m)
def decode(d,name,v,y,n,radius,bin_dir):
    f=d/(name+".ivf");f.write_bytes(v)
    rec,fs,limits=check_wire.parse(v,"motion",lambda b:n.candidates([b])[0],G,max_frames=8,radius=radius)
    need(rec==y,"actual parsed reconstruction")
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(bin_dir/exe)]+args,capture_output=True,timeout=35)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        need(Path(str(f)+"."+suf).read_bytes()==y,"external pixels "+exe)
    return dict(limits=limits,frames=len(fs),dual_decoder_exact=True)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True);p.add_argument("--bin-dir",type=Path)
    p.add_argument("--gpu",action="store_true");a=p.parse_args()
    if a.gpu:scope=bounded_gpu();initial=guard.gpu_snapshot()
    else:need(a.bin_dir is not None,"decoders")
    a.out.mkdir(parents=True,exist_ok=False)
    lib,motion,cubin=build(a.out/"build",a.gpu,a.gpu)
    n=NativeCPU(lib,G,max_frames=8);raw=source(n)
    rows=[];expected=None
    if not a.gpu:
        for r in (16,32):
            v,y,l,m=execute(raw,(0,),n,motion,radius=r)
            row=assess(raw,v,y,l,m,r)
            row.update(decode(a.out,"radius"+str(r),v,y,n,r,a.bin_dir))
            rows.append(row);print("ROW",json.dumps(row),flush=True)
        need(rows[-1]["wide"]>0 and rows[-1]["j"]<rows[0]["j"],"large translation utility")
    else:
        prior=json.loads((Path(__file__).resolve().parent/"results/hier32/cpu-report.json").read_text())
        need(prior["input_sha256"]==sha(raw),"fixture")
        v,y,l,m=execute(raw,(0,),n,motion,radius=32)
        expected=assess(raw,v,y,l,m,32)
        need(all(expected[k]==prior["rows"][1][k] for k in ("ivf_sha256","recon_sha256","j","wide")),"prior exact")
        g,z,b,gm=execute(raw,(0,),n,motion,cubin,batch=True,radius=32)
        need((g,z,b)==(v,y,l),"GPU full parity")
        need(all(x["output_sha256"]==q["output_sha256"] for x,q in zip(m["search"],gm["search"])),"GPU search")
        need(gm["device"]["launches"]==14 and gm["device"]["context_destroyed"],"launch/cleanup")
        (a.out/"radius32.ivf").write_bytes(g)
        rows=[expected,assess(raw,g,z,b,gm,32)]
    result=dict(schema="gpu-av1-hier32-v1",input_sha256=sha(raw),rows=rows,
        scope="controlled reconstructed-source translation, even integer displacement, +/-32 coarse step4 and local step2, optional profile, not real-corpus quality")
    if a.gpu:result.update(initial=initial,after=guard.gpu_snapshot(require_idle=False),resource_scope=scope,cubin_sha256=sha(cubin))
    (a.out/"report.json").write_text(json.dumps(result,sort_keys=True,indent=2)+"\n")
    print("REPORT",json.dumps(result),flush=True)
    signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
