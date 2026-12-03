#!/usr/bin/env python3
"""Bounded functional baseline pilot; preserve exact commands and decoder hashes."""
import argparse, hashlib, json, pathlib, subprocess, time, os
from measure_rd import read_metrics

def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--bin-dir",type=pathlib.Path,required=True)
    p.add_argument("--input-dir",type=pathlib.Path,required=True)
    p.add_argument("--out-dir",type=pathlib.Path,required=True)
    p.add_argument("--clips",nargs="+",default=["natural","screen","texture","scene"])
    p.add_argument("--tracks",nargs="+",choices=["all-intra","low-delay"],default=["all-intra","low-delay"])
    p.add_argument("--encoders",nargs="+",choices=["svt","aom"],default=["svt","aom"])
    a=p.parse_args()
    b=a.bin_dir.resolve(); out=a.out_dir.resolve();out.mkdir(parents=True,exist_ok=True)
    rows=[]; failures=[]
    def run(cmd,log):
        start=time.monotonic()
        with log.open("w") as f:
            r=subprocess.run([str(x) for x in cmd],stdout=f,stderr=subprocess.STDOUT,timeout=30)
        if r.returncode: raise RuntimeError(f"{cmd[0]} exit {r.returncode}; {log}")
        return (time.monotonic()-start)*1000
    for clip in a.clips:
        src=(a.input_dir/(clip+".yuv")).resolve()
        assert src.stat().st_size==294912
        for track in a.tracks:
            for enc in a.encoders:
                for qp in (20,30,40,50):
                    name=f"{clip}-{track}-{enc}-{qp}"
                    v=out/(name+".ivf"); w=out/(name+"-repeat.ivf")
                    try:
                        if enc=="svt":
                            cmd=[b/"SvtAv1EncApp","-i",src,"-b",v,"-w",192,"-h",256,"-n",4,"--fps-num",30,"--fps-denom",1,"--input-depth",8,"--preset",10,"--lp",1,"--rc",0,"--aq-mode",0,"--qp",qp,"--scd",0,"--enable-tf",0,"--keyint",1 if track=="all-intra" else 4]
                            if track=="low-delay": cmd+=["--pred-struct",1,"--lookahead",0]
                        else:
                            cmd=[b/"aomenc","--ivf","--i420","--width=192","--height=256","--fps=30/1","--limit=4","--threads=1","--lag-in-frames=0","--end-usage=q",f"--cq-level={qp}","-o",v,src]
                            if track=="all-intra": cmd+=["--usage=2","--cpu-used=8"]
                            else: cmd+=["--usage=1","--cpu-used=8","--kf-min-dist=4","--kf-max-dist=4","--auto-alt-ref=0"]
                        ms=run(cmd,out/(name+".encode.log"))
                        run([w if x==v else x for x in cmd],out/(name+".repeat.log"))
                        if v.read_bytes()!=w.read_bytes(): raise RuntimeError("nondeterministic repeated encode")
                        y=out/(name+".aom.yuv"); z=out/(name+".dav.yuv")
                        run([b/"aomdec","--i420","--rawvideo","--threads=1","-o",y,v],out/(name+".aom.log"))
                        run([b/"dav1d","-q","--threads",1,"--strict",1,"--muxer","yuv","-i",v,"-o",z],out/(name+".dav.log"))
                        if y.read_bytes()!=z.read_bytes() or y.stat().st_size!=src.stat().st_size: raise RuntimeError("dual decoder mismatch")
                        rows.append(dict(clip=clip,track=track,encoder=enc,qp=qp,command=list(map(str,cmd)),input_sha256=sha(src),ivf_sha256=sha(v),decoded_sha256=sha(y),bytes=v.stat().st_size,rate_bps=v.stat().st_size*60,deterministic=True,dual_decode_exact=True,encode_wall_ms=ms,**read_metrics(src,y,192,256,4)))
                    except Exception as e:
                        failures.append(dict(clip=clip,track=track,encoder=enc,qp=qp,error=str(e)))
    report=dict(schema="gpu-av1-d02-functional-pilot-v1",cpu_affinity=sorted(os.sched_getaffinity(0)),binary_sha256={x:sha(b/x) for x in ("SvtAv1EncApp","aomenc","aomdec","dav1d")},rows=rows,failures=failures,limitations="4 synthetic frames per clip; wall times diagnostic; presets not equivalent; frame type and temporal reference audit pending")
    (out/"pilot.json").write_text(json.dumps(report,sort_keys=True,indent=2,allow_nan=False)+"\n")
    print(json.dumps(dict(rows=len(rows),failures=failures,pilot_sha256=sha(out/"pilot.json"))))
    return int(bool(failures))
if __name__=="__main__": raise SystemExit(main())
