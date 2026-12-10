"""Create bounded tuning clips from full strict decode receipts.
All source selections fixed before content inspection/encoding; no holdout access.
"""
import argparse,hashlib,json
from fractions import Fraction
from pathlib import Path
from benchmark_core import need,sha256,run
from source_admission import framehash,pin_tools

FRAMES=360
FPS=30
WIDTH=1920
HEIGHT=1080
FRAME_BYTES=WIDTH*HEIGHT*3//2

def indices(first,source_fps):
    need(type(first) is int and first>=0 and source_fps in (30,50),"selection scope")
    return [first+(i*source_fps+FPS//2)//FPS for i in range(FRAMES)]

def normalize(ffmpeg,source,proof,out,first,source_fps,source_sha):
    source,proof,out=map(Path,(source,proof,out))
    receipt=json.loads((proof/"receipt.json").read_text());meta=receipt["meta"]
    need(sha256(source)==source_sha==receipt["source_sha256"],"source identity")
    need((meta["width"],meta["height"])==(WIDTH,HEIGHT) and Fraction(meta["avg_frame_rate"])==source_fps,"source geometry/fps")
    ledger=proof/"source.framehash";need(sha256(ledger)==receipt["normalized_hash_manifest_sha256"],"source ledger identity")
    hashes=framehash(ledger,source_fps,receipt["frames"],Fraction(receipt["first_pts_seconds"]),FRAME_BYTES,Fraction(meta["time_base"]))
    selected=indices(first,source_fps);need(selected[-1]<len(hashes),"source extent")
    # Select source frame ordinals, not interpolated images. The 50fps arm
    # drops frames according to nearest-index 50->30 (0,2,3 of each 5).
    expr=f"between(n,{first},{selected[-1]})"
    if source_fps==50:expr+="*(eq(mod(n-"+str(first)+",5),0)+eq(mod(n-"+str(first)+",5),2)+eq(mod(n-"+str(first)+",5),3))"
    out.mkdir(parents=True,exist_ok=False)
    raw=out/"tuning.yuv"
    cmd=[str(ffmpeg),"-nostdin","-v","error","-xerror","-threads","2","-i",str(source),"-map","0:v:0","-an","-vf",f"select='{expr}'","-fps_mode","passthrough","-frames:v",str(FRAMES),"-pix_fmt","yuv420p","-f","rawvideo",str(raw)]
    run(cmd,out/"decode.log",120)
    need(raw.stat().st_size==FRAMES*FRAME_BYTES,"normalized extent")
    with raw.open("rb") as f:
        for i in selected:need(hashlib.sha256(f.read(FRAME_BYTES)).hexdigest()==hashes[i],"normalized frame/source mismatch")
        need(not f.read(1),"trailing bytes")
    need(sha256(source)==source_sha,"source changed")
    return dict(source_sha256=source_sha,normalized_sha256=sha256(raw),source_hash_manifest_sha256=sha256(ledger),width=WIDTH,height=HEIGHT,fps=FPS,frames=FRAMES,source_fps=source_fps,source_first=selected[0],source_last=selected[-1],source_indices=selected,raw_bytes=raw.stat().st_size,path=str(raw),command=cmd)

def main():
    p=argparse.ArgumentParser()
    for k in ("ffmpeg","ffprobe","pins","source","proof","out"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--first",type=int,required=True);p.add_argument("--source-fps",type=int,required=True);p.add_argument("--source-sha",required=True)
    a=p.parse_args();pins=json.loads(a.pins.read_text());need(pin_tools(a.ffmpeg,a.ffprobe)==pins,"toolchain drift")
    result=normalize(a.ffmpeg,a.source,a.proof,a.out,a.first,a.source_fps,a.source_sha)
    need(pin_tools(a.ffmpeg,a.ffprobe)==pins,"toolchain drift")
    (a.out/"receipt.json").write_text(json.dumps(result,indent=2)+"\n")
    print("B00_TUNING",json.dumps({k:v for k,v in result.items() if k!="source_indices"},sort_keys=True),flush=True)
if __name__=="__main__":main()
