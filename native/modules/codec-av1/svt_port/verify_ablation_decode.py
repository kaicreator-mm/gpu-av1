#!/usr/bin/env python3
"""Verify pinned native ablation artifacts, decode once per byte identity.
Never infer actual GPU work from stream equality alone.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess

EXPECTED_RESULTS="c90dff39e2edf186b24fc780a06cde3a0af7a7d5f0bf612feb4ab775865662bb"
EXPECTED_SUMMARY="883fd59a651d9e3f40bc4ef7e53d102aa2a771623355220862c95d1de123e605"
PANELS={"bbb":"8461e66a7ef754faf368716a5358ef85789d4d6fca3002032be5c70bacf50ef3",
        "misty":"32d18fb55dce726056d27e4b3dbbca372f32c0ea806540df225aed39d62b9849"}
ARMS=("native","me","rd","both")
def need(b,m):
    if not b: raise ValueError(m)
def digest(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def counts(log,prefix):
    lines=[l for l in log.splitlines() if l.startswith(prefix)]
    need(len(lines)==1,"missing/ambiguous "+prefix)
    return {k:int(v) for k,v in re.findall(r"(\w+)=(\d+)",lines[0])}
def verify(root,out):
    need(digest(root/"results.json")==EXPECTED_RESULTS,"results hash")
    need(digest(root/"summary.json")==EXPECTED_SUMMARY,"summary hash")
    obj=json.loads((root/"results.json").read_text())
    need(obj["status"]=="COMPLETE_DIAGNOSTIC","incomplete ablation")
    rows={(r["panel"],r["rep"],r["arm"]):r for r in obj["rows"]}
    need(len(rows)==len(obj["rows"])==16 and set(rows)=={(p,i,a) for p in PANELS for i in range(2) for a in ARMS},"matrix")
    out.mkdir(exist_ok=False)
    report={"status":"INCOMPLETE","records":[],"decodes":[]}
    def save():
        tmp=out/"receipt.tmp";tmp.write_text(json.dumps(report,indent=2)+"\n");tmp.replace(out/"receipt.json")
    save()
    for (panel,i,arm),r in sorted(rows.items()):
        stem=f"{panel}-{i}-{arm}"
        p=root/(stem+".ivf")
        h=digest(p)
        need(h==PANELS[panel],stem+" mismatch")
        log=(root/(stem+".log")).read_text()
        if arm=="native":
            need(not r["counts"] and "R9_HME_DEVICE mode=" not in log,"native contaminated")
        else:
            c=counts(log,"R9_HME_DEVICE mode=physical ")
            need(c==r["counts"] and c["terminal"]==c["failed"]==0,stem+" owner identity")
            need(c["uploads"]==c["retired"],stem+" retirement")
            need((c["jobs"]>0 and c["full_jobs"]>0) if arm in ("me","both") else c["jobs"]==c["full_jobs"]==0,stem+" ME consumption")
            need(c["rd_jobs"]>0 if arm in ("rd","both") else c["rd_jobs"]==0,stem+" RDOQ consumption")
            if arm in ("me","both"):
                live=counts(log,"R9_ME_LIVE ")
                need(live["hme"]==c["jobs"] and live["fullpel"]==c["full_jobs"],stem+" native ME consumption")
        report["records"].append(dict(panel=panel,rep=i,arm=arm,ivf_sha256=h,log_sha256=digest(root/(stem+".log")),counts=r["counts"]))
        save()
    for panel in PANELS:
        p=root/(panel+"-0-me.ivf")
        hashes={}
        for decoder in ("libdav1d","libaom-av1"):
            target=out/(panel+"-"+decoder+".framehash")
            cmd=["ffmpeg","-nostdin","-v","error","-xerror","-threads","2","-c:v",decoder,"-i",str(p),"-map","0:v:0","-threads","1","-pix_fmt","yuv420p","-f","framehash","-hash","sha256",str(target)]
            subprocess.run(cmd,timeout=120,check=True)
            data=[l.split(",") for l in target.read_text().splitlines() if l and not l.startswith("#")]
            need(len(data)==180,"frame count")
            hashes[decoder]=[(int(x[2]),int(x[4]),x[5].strip()) for x in data]
            need(all(x[1]==1920*1080*3//2 and re.fullmatch(r"[0-9a-f]{64}",x[2]) for x in hashes[decoder]),"decoded frame extent")
        need(hashes["libdav1d"]==hashes["libaom-av1"],"decoder mismatch")
        probe=subprocess.run(["ffprobe","-v","error","-select_streams","v:0","-show_frames","-show_entries","frame=key_frame,pict_type,width,height","-of","json",str(p)],capture_output=True,text=True,timeout=120,check=True)
        frames=json.loads(probe.stdout)["frames"]
        need(len(frames)==180 and all(x["width"]==1920 and x["height"]==1080 for x in frames),"probe extent")
        keys=[i for i,x in enumerate(frames) if x["key_frame"]==1]
        need(len(keys)>=2 and keys[0]==0,"multiple GOPs")
        report["decodes"].append(dict(panel=panel,representative=p.name,ivf_sha256=PANELS[panel],frames=180,keyframes=keys,framehash_sha256={k:digest(out/(panel+"-"+k+".framehash")) for k in hashes},exact_frame_pairs=180))
        save()
    report["status"]="COMPLETE_DIAGNOSTIC";save()
    print(json.dumps({"status":report["status"],"streams":len(report["records"]),"decodes":report["decodes"]}))
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("root",type=Path);ap.add_argument("output",type=Path);a=ap.parse_args();verify(a.root,a.output)
