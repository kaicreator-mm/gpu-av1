"""B00 source/toolchain admission and bounded full-video streaming verifier.
Does not authorize candidate timing; caller owns prospective protocol/leases.
"""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
from fractions import Fraction
from benchmark_core import need,sha256,run

def pin_tools(ffmpeg,ffprobe):
    result={}
    for tool in (ffmpeg,ffprobe):
        path=Path(tool).resolve()
        lines=subprocess.check_output(["ldd",str(path)],text=True,timeout=10).splitlines()
        need(not any("not found" in s for s in lines),"missing shared lib")
        libs={}
        for s in lines:
            m=re.search(r"=>\s+(/\S+)\s+\(",s) or re.search(r"^\s*(/\S+)\s+\(",s)
            if m:
                q=Path(m[1]).resolve();libs[str(q)]=sha256(q)
        version=subprocess.check_output([str(path),"-version"],text=True,timeout=10)
        need(libs,"dynamic dependency list missing")
        result[str(path)]={"sha256":sha256(path),"version":version,"libraries":libs}
    need(any("libaom.so" in k for v in result.values() for k in v["libraries"]),"libaom absent")
    need(any("libSvtAv1Enc.so" in k for v in result.values() for k in v["libraries"]),"SVT absent")
    return result

def probe(ffprobe,source):
    m=json.loads(subprocess.check_output([str(ffprobe),"-v","error","-select_streams","v:0","-show_entries","stream=codec_name,width,height,r_frame_rate,avg_frame_rate,duration,nb_frames,pix_fmt,start_pts,time_base","-of","json",str(source)],timeout=30))["streams"]
    need(len(m)==1,"video stream");return m[0]

def framehash(path,fps,frames,start=Fraction(0),frame_bytes=None,source_tick=None):
    # ffmpeg framehash v2: stream,dts,pts,duration,size,hash
    hashes=[];pts=[];tb=None
    with Path(path).open() as f:
        for line in f:
            if line.startswith("#tb 0:"):tb=Fraction(line.split(":",1)[1].strip())
            elif not line.startswith("#") and line.strip():
                s=[x.strip() for x in line.split(",")]
                need(len(s)==6 and s[0]=="0" and re.fullmatch("[0-9a-f]{64}",s[5]),"invalid framehash")
                need(frame_bytes is None or int(s[4])==frame_bytes,"decoded frame byte count")
                pts.append(int(s[2]));hashes.append(s[5])
    need(tb is not None and len(pts)==frames and all(a<b for a,b in zip(pts,pts[1:])),"frame count/order")
    # A coarse source timebase cannot represent 1/30 exactly. Permit only
    # nearest-tick rounding on that actual timebase, never accumulated drift.
    tolerance=Fraction(0)
    if source_tick is not None:
        need(tb==source_tick and tb<=Fraction(1,2*fps),"source timebase")
        if Fraction(1,fps)/tb%1:tolerance=tb/2
    need(all(abs(p*tb-start-Fraction(i,fps))<=tolerance for i,p in enumerate(pts)),"frame PTS")
    return hashes

def verify_source(ffmpeg,ffprobe,source,out,*,w,h,fps,frames,threads):
    need(1<=threads<=16 and 1<=fps<=60 and 2<=frames<=36000 and w%2==h%2==0 and 64<=w<=1920 and 64<=h<=1080,"source bounds")
    out=Path(out);out.mkdir(exist_ok=False,parents=True)
    identity=sha256(source);meta=probe(ffprobe,source)
    need(int(meta["width"])==w and int(meta["height"])==h and Fraction(meta["avg_frame_rate"])==fps,"source geometry/rate")
    if meta.get("nb_frames") not in (None,"N/A"):need(int(meta["nb_frames"])==frames,"source frame extent")
    start=Fraction(int(meta["start_pts"]))*Fraction(meta["time_base"])
    # No -frames cap: strict entire input decode, exact frame count and timebase.
    cmd=[str(ffmpeg),"-nostdin","-v","error","-xerror","-copyts","-threads",str(threads),"-i",str(source),"-map","0:v:0","-an","-pix_fmt","yuv420p","-fps_mode","passthrough","-enc_time_base","demux","-f","framehash","-hash","sha256",str(out/"source.framehash")]
    run(cmd,out/"decode.log",360)
    hashes=framehash(out/"source.framehash",fps,frames,start, w*h*3//2,Fraction(meta["time_base"]))
    need(sha256(source)==identity,"source changed")
    receipt=dict(source_sha256=identity,meta=meta,frames=len(hashes),first_pts_seconds=str(start),source_timebase=meta["time_base"],normalized_hash_manifest_sha256=sha256(out/"source.framehash"),command=cmd)
    (out/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n")
    return receipt

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--ffmpeg",type=Path,required=True);p.add_argument("--ffprobe",type=Path,required=True);p.add_argument("--out",type=Path,required=True)
    p.add_argument("--source",type=Path);p.add_argument("--frames",type=int);p.add_argument("--w",type=int,default=1920);p.add_argument("--h",type=int,default=1080);p.add_argument("--fps",type=int,default=30);p.add_argument("--threads",type=int,default=1)
    a=p.parse_args()
    if a.source:
        print(json.dumps(verify_source(a.ffmpeg,a.ffprobe,a.source,a.out,w=a.w,h=a.h,fps=a.fps,frames=a.frames,threads=a.threads),sort_keys=True))
    else:
        pins=pin_tools(a.ffmpeg,a.ffprobe)
        with a.out.open("x") as f:json.dump(pins,f,indent=2)
        print("B00_TOOLCHAIN",len(pins),"tools",sum(len(v["libraries"]) for v in pins.values()),"dependency entries",sha256(a.out))
if __name__=="__main__":main()
