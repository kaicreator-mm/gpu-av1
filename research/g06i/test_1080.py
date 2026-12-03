#!/usr/bin/env python3
"""Actual 1080 coded/display dimensions and bottom partial-SB prediction."""
import argparse,hashlib,json,subprocess,sys
from pathlib import Path
from encode_cli import build,execute,NativeCPU,sha,need
from codec_aligned import edge_pad
from test_aligned import texture
import check_wire
G=(1920,1080);I=(1920,1088);FRAME=1920*1080*3//2
def source(t):
    raw=bytearray(texture(*G,t));off=0
    for scale in (1,2,2):
        w,h=G[0]//scale,G[1]//scale
        # A non-flat, nonperiodic bottom boundary in both luma and chroma.
        for y in range(h-56//scale,h):
            for x in range(w):
                raw[off+y*w+x]=40+((x//(19//scale)+y//(5//scale)+t*2)*7)%180
        off+=w*h
    return bytes(raw)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--out",type=Path,required=True)
    p.add_argument("--bin-dir",type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    lib,motion,_=build(a.out/"build")
    n=NativeCPU(lib,I,max_frames=4)
    raw=source(0)+source(1)
    v,y,l,m=execute(raw,(0,),n,motion,visible_geometry=G)
    print("ENCODED",len(v),m["wall_ms"],flush=True)
    f=a.out/"native1080.ivf";f.write_bytes(v)
    # Verify actual sequence dimensions, entropy symbols, edge context and
    # reference state with the developer parser, plus both external decoders.
    rec,fs,limits=check_wire.parse(v,"motion",lambda b:n.candidates([b])[0],G)
    need(rec==y and len(y)==2*FRAME,"parser visible reconstruction")
    counts=dict(mv=0,edge_mv=0,edge_ac=0)
    for i,fr in enumerate(fs):
        blocks=l["frames"][i]["blocks"];expected=[]
        for b in blocks:
            for pl in b["planes"]:
                q=[0]*1024
                for pos,val in pl["nonzero"]:q[pos]=val
                expected.append(q)
                if b["y"]==16:counts["edge_ac"]+=any(q[1:])
        need(fr.pop("coeffs")==expected,"coefficient parity")
        need(fr["recon_sha256"]==sha(edge_pad(y[i*FRAME:(i+1)*FRAME],G)),"reference padding identity")
        if fr["type"]:
            need(fr["reference_sha256"]==sha(edge_pad(y[(i-1)*FRAME:i*FRAME],G)),"edge LAST")
            for b,r in zip(blocks,fr["stats"].pop("motion")):
                need(all(r[k]==b[k] for k in r),"actual motion")
                if b["mode"]=="NEWMV":
                    counts["mv"]+=1;counts["edge_mv"]+=b["y"]==16
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(a.bin_dir/exe)]+args,capture_output=True,timeout=40)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        actual=Path(str(f)+"."+suf).read_bytes()
        if actual!=y:
            print("MISMATCH",exe,len(actual),len(y),next((i for i,(u,v) in enumerate(zip(actual,y)) if u!=v),None),flush=True)
        need(actual==y,("decoder pixels",exe))
    need(counts["edge_ac"]>0 and counts["edge_mv"]>0,"bottom feature coverage")
    report=dict(schema="gpu-av1-native1080-v1",geometry=G,internal=I,frames=fs,limits=limits,
        counts=counts,bytes=len(v),input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),
        metrics=m,dual_decoder_exact=True,native_sha256=sha(lib.read_bytes()),scope="actual coded1080, padded analysis and reference edge extension only; fixed SB64, CPU")
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("REPORT",json.dumps({k:report[k] for k in ("geometry","counts","bytes","limits","ivf_sha256","recon_sha256","dual_decoder_exact")}),flush=True)
if __name__=="__main__":main()
