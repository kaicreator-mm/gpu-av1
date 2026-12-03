#!/usr/bin/env python3
"""Audit displayed frame types and timestamps for already encoded D02 IVF files.
This is a displayed-frame check, not an independent normative reference parser.
"""
import argparse, hashlib, json, pathlib, subprocess, shutil

def digest(p): return hashlib.sha256(p.read_bytes()).hexdigest()
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--pilot",type=pathlib.Path,required=True)
    p.add_argument("--full-dir",type=pathlib.Path,required=True)
    p.add_argument("--delta-dir",type=pathlib.Path,required=True)
    p.add_argument("--output",type=pathlib.Path,required=True)
    a=p.parse_args()
    ff=pathlib.Path(shutil.which("ffprobe")).resolve()
    pilot=json.loads(a.pilot.read_text())
    rows=[]
    for r in pilot["rows"]:
        name=f"{r['clip']}-{r['track']}-{r['encoder']}-{r['qp']}.ivf"
        root=a.delta_dir if r["track"]=="low-delay" and r["encoder"]=="aom" else a.full_dir
        f=root/name
        if digest(f)!=r["ivf_sha256"]: raise ValueError(f"input identity mismatch: {name}")
        cmd=[str(ff),"-v","error","-select_streams","v:0","-show_frames","-show_entries","frame=key_frame,pict_type,pts","-of","json",str(f)]
        result=subprocess.run(cmd,check=True,capture_output=True,text=True,timeout=20)
        frames=json.loads(result.stdout)["frames"]
        expected=["I"]*4 if r["track"]=="all-intra" else ["I","P","P","P"]
        ok=([x["pict_type"] for x in frames]==expected and
            [x["key_frame"] for x in frames]==[int(x=="I") for x in expected] and
            [x["pts"] for x in frames]==list(range(4)))
        rows.append(dict(clip=r["clip"],track=r["track"],encoder=r["encoder"],qp=r["qp"],
                         ivf_sha256=r["ivf_sha256"],frames=frames,displayed_frame_contract=ok))
    report=dict(schema="gpu-av1-d02-displayed-frame-audit-v1",ffprobe_sha256=digest(ff),
                ffprobe_version=subprocess.check_output([str(ff),"-version"],text=True).splitlines()[0],
                pilot_sha256=digest(a.pilot),rows=rows,passed=sum(r["displayed_frame_contract"] for r in rows),
                scope="displayed frame type/key flag/PTS only; no assertion of hidden-frame or reference-slot legality")
    a.output.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps({"passed":report["passed"],"total":len(rows),"sha256":digest(a.output)}))
    return int(report["passed"]!=len(rows))
if __name__=="__main__": raise SystemExit(main())
