"""Bounded full-clip CPU comparator runner; no product admission or candidate route.
Caller must enforce approved protocol, external leases and machine resource gate.
"""
import json
import math
import re
import subprocess
import time
from pathlib import Path
from fractions import Fraction
from benchmark_core import need,sha256,commands,run
from source_admission import pin_tools,framehash
from ivf_audit import audit_ivf
from gop_audit import audit_gop

def measure_full(ffmpeg,ffprobe,source,source_receipt,tool_pins,out,*,arm,crf,gop,threads,timeout):
    """Strict verified full-video input; disk contains compressed stream + hashes,
    not entire raw decoded pictures. Wall time includes demux/source decode.
    Compare only against identically scoped measurements, never raw-core timing.
    """
    source,out=Path(source),Path(out)
    receipt=json.loads(Path(source_receipt).read_text())
    meta=receipt["meta"];w,h,frames=int(meta["width"]),int(meta["height"]),int(receipt["frames"])
    fps=Fraction(meta["avg_frame_rate"])
    need(fps.denominator==1 and 1<=fps<=60 and 2<=frames<=36000,"full video scope")
    fps=int(fps)
    need(2<=gop<=frames and 1<=threads<=16 and 30<=timeout<=7200,"bounded full run")
    need(sha256(source)==receipt["source_sha256"],"source changed")
    hashes=Path(source_receipt).parent/"source.framehash"
    need(sha256(hashes)==receipt["normalized_hash_manifest_sha256"],"source manifest changed")
    framehash(hashes,fps,frames,Fraction(receipt["first_pts_seconds"]),w*h*3//2,Fraction(meta["time_base"]))
    expected=json.loads(Path(tool_pins).read_text())
    need(pin_tools(ffmpeg,ffprobe)==expected,"toolchain drift")
    # Reuse identical eligible encoder settings from the bounded core,
    # replacing only raw input, frame cap and output timebase.
    ivf=out/"output.ivf"
    base,raw,cmd=commands(ffmpeg,source,ivf,w,h,min(frames,360),fps,min(gop,360),threads,arm,crf)
    i=cmd.index("-i");tail=cmd[i+2:];j=tail.index("-frames:v");del tail[j:j+2]
    tail[tail.index("-g")+1]=str(gop);tail[tail.index("-keyint_min")+1]=str(gop)
    cmd=base+["-threads",str(threads),"-i",str(source),"-map","0:v:0","-vf","setpts=PTS-STARTPTS,format=yuv420p","-fps_mode","passthrough","-enc_time_base",f"1:{fps}"]+tail
    out.mkdir(parents=True,exist_ok=False)
    t=time.perf_counter_ns();run(cmd,out/"encode.log",timeout);ns=time.perf_counter_ns()-t
    wire=audit_ivf(ivf,w=w,h=h,fps=fps,frames=frames)
    gop_proof=audit_gop(ffprobe,ivf,frames=frames,fps=fps,gop=gop,timeout=timeout)
    decoded=[]
    for decoder in ("libdav1d","libaom-av1"):
        p=out/(decoder+".framehash")
        run(base+["-threads",str(threads),"-c:v",decoder,"-i",str(ivf),"-map","0:v:0","-an","-pix_fmt","yuv420p","-fps_mode","passthrough","-enc_time_base","demux","-f","framehash","-hash","sha256",str(p)],out/(decoder+".log"),timeout)
        decoded.append(framehash(p,fps,frames,frame_bytes=w*h*3//2))
    need(decoded[0]==decoded[1],"dual decoder mismatch")
    # Compare decoded source and decoded encoded stream with identical normalized
    # timestamps; no original raw video materialization.
    for metric in ("psnr","ssim"):
        graph=f"[0:v]setpts=PTS-STARTPTS,format=yuv420p,settb=1/{fps}[ref];[1:v]setpts=PTS-STARTPTS,format=yuv420p,settb=1/{fps}[dist];[dist][ref]{metric}=shortest=1:stats_file={metric}.frames"
        # Stats file path is fixed within a dedicated out directory.
        args=[str(Path(ffmpeg).resolve()),"-nostdin","-hide_banner","-loglevel","info","-xerror","-threads",str(threads),"-i",str(source.resolve()),"-threads",str(threads),"-c:v","libdav1d","-i",str(ivf.resolve()),"-filter_complex_threads",str(min(threads,4)),"-filter_complex",graph,"-an","-f","null","-"]
        with (out/(metric+".log")).open("xb") as f:
            subprocess.run(args,cwd=out,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=timeout)
        with (out/(metric+".frames")).open() as f:
            need(sum(1 for line in f if line.startswith("n:"))==frames,"metric frame count")
    psnr=re.findall(r"average:([\d.]+|inf)",(out/"psnr.log").read_text())
    ssim=re.findall(r"All:([\d.]+)",(out/"ssim.log").read_text())
    need(psnr and ssim,"quality metrics missing");q=float(psnr[-1]);ss=float(ssim[-1]);need(0<=ss<=1 and (math.isfinite(q) and q>=0 or q==math.inf),"quality")
    need(sha256(source)==receipt["source_sha256"] and pin_tools(ffmpeg,ffprobe)==expected,"post-run source/toolchain drift")
    result=dict(scope="full-video source-decode+CPU-encode diagnostic; not raw-core or product timing",source_sha256=receipt["source_sha256"],source_manifest_sha256=receipt["normalized_hash_manifest_sha256"],tool_pins_sha256=sha256(tool_pins),arm=arm,crf=crf,threads=threads,gop=gop,frames=frames,fps=fps,encode_ns=ns,throughput_fps=frames*1e9/ns,bitrate_bps=wire["payload_bytes"]*8*fps/frames,psnr_db=q if math.isfinite(q) else "inf",ssim=ss,dual_decoder_exact=True,ivf_sha256=sha256(ivf),command=cmd,**wire,**gop_proof)
    with (out/"receipt.json").open("x") as f:json.dump(result,f,indent=2,allow_nan=False)
    return result
