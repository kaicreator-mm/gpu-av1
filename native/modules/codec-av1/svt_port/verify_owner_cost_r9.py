#!/usr/bin/env python3
"""Bounded C01 real native owner cost diagnostic, not a throughput benchmark."""
import argparse
import contextlib
import json
from pathlib import Path
import re
import subprocess
import sys
from run_native_r9 import clean_env, gpu_admission, pinned

KINDS = ("upload_pack", "upload_wait", "me_prepare", "coeff_pack", "wave_wall",
         "retire_wall", "hme_queue", "hme_caller", "fullpel_queue", "fullpel_caller",
         "coeff_queue", "coeff_caller", "retire_queue", "retire_caller")

def need(ok, why):
    if not ok:
        raise ValueError(why)

def fields(line):
    return {k:int(v) for k,v in re.findall(r"(\w+)=(\d+)", line)}

def validate(log, physical):
    prefix = "R9_HME_DEVICE mode=" + ("physical " if physical else "isolated_test ")
    rows = [x for x in log.splitlines() if x.startswith(prefix)]
    need(len(rows)==1, "owner mode/record")
    owner = fields(rows[0])
    costs = {}
    for x in log.splitlines():
        if not x.startswith("R9_COST "):
            continue
        m = re.fullmatch(r"R9_COST kind=(\w+) calls=(\d+) ns=(\d+) max_ns=(\d+)", x)
        need(m and m[1] not in costs, "duplicate/malformed cost")
        n,t,mx = map(int,m.groups()[1:])
        need(mx<=t<=n*mx and (n!=0 or (t==mx==0)), "cost extent")
        costs[m[1]] = dict(calls=n,ns=t,max_ns=mx)
    need(set(costs)==set(KINDS), "cost schema")
    count = lambda k: costs[k]["calls"]
    need(owner["failed"]==owner["terminal"]==0, "terminal")
    need(owner["uploads"]==owner["retired"]==count("upload_pack")==count("upload_wait"),"upload retirement")
    for k,n in (("hme",owner["selected"]),("fullpel",owner["full_selected"]),
                ("coeff",owner["rd_selected"]),("retire",owner["ends"])):
        need(count(k+"_queue")==count(k+"_caller")==n,"owner coverage "+k)
        need(costs[k+"_queue"]["ns"]<=costs[k+"_caller"]["ns"],"queue subset "+k)
    need(count("me_prepare")==owner["selected"]+owner["full_selected"],"ME preparation")
    need(count("coeff_pack")==owner["rd_waves"] and count("retire_wall")==owner["ends"],"wave/retire coverage")
    need(count("wave_wall")>0 and owner["jobs"]>0 and owner["rd_jobs"]>0,"actual work")
    need(owner["rd_selected"]==owner["rd_jobs"],"coeff coverage")
    if physical:
        need(owner["full_jobs"]>0 and owner["full_jobs"]==owner["full_selected"],"physical Fullpel")
    for prefix in ("R9_RESIDUAL_LIVE ",):
        rows=[x for x in log.splitlines() if x.startswith(prefix)]
        need(len(rows)==1,"shadow record")
        k=fields(rows[0])
        need(k["selected"]==k["checked"]==owner["rd_jobs"],"shadow coverage")
    return dict(owner=owner,costs=costs)

def self_test(paths):
    need(len(paths)==2,"two isolated logs")
    for p in paths:
        log=p.read_text()
        validate(log,False)
        bad = (log.replace("R9_COST kind=upload_pack","R9_COST kind=upload_wait",1),
               log.replace("terminal=0","terminal=1",1),
               log.replace("R9_COST kind=coeff_queue","R9_COST kind=unknown",1),
               log.replace("mode=isolated_test","mode=physical",1))
        for x in bad:
            try: validate(x,False)
            except ValueError: pass
            else: raise ValueError("accepted corrupt log")
        print("R9_COST_VALIDATOR_PASS",p.name,"negative=4")

def run(manifest,output,preflight):
    cfg=json.loads(manifest.read_text())
    files={}
    for k,v in cfg["files"].items():
        p=Path(v["path"]).resolve(strict=True)
        pinned(p,v["sha256"])
        files[k]=p
    need(set(files)=={"svt","lib","svt_lib","me","full","residual","bbb_yuv","bbb_ref","misty_yuv","misty_ref"},"manifest extent")
    panels=(("bbb",48,10),("misty",24,8))
    for name,n,p in panels:
        need(files[name+"_yuv"].stat().st_size==n*1920*1080*3//2,"YUV extent")
    if preflight:
        print("R9_COST_PREFLIGHT pinned=10");return 0
    with contextlib.ExitStack() as stack:
        fds,reason=gpu_admission(stack)
        if fds is None:
            print("R9_COST_NO_DISPATCH reason="+reason);return 42
        output.mkdir(exist_ok=False)
        records=[]
        def save(status):
            tmp=output/"results.tmp"
            tmp.write_text(json.dumps(dict(status=status,manifest=cfg,records=records),indent=2)+"\n")
            tmp.replace(output/"results.json")
        def idle():
            p=subprocess.run(["nvidia-smi","--query-compute-apps=pid","--format=csv,noheader"],capture_output=True,text=True,timeout=5,check=True)
            need(not p.stdout.strip(),"foreign or retained process")
        try:
            for name,n,preset in panels:
                idle()
                env=clean_env()
                env.update(R9_ME_SHARED_FD=str(fds[0]),R9_ME_PROJECT_FD=str(fds[1]),
                           R9_ME_CPU_LIB=str(files["lib"]),R9_ME_BATCH="1",R9_ME_MAP="1",R9_ME_VERIFY="1",
                           R9_ME_DEVICE_PHYSICAL_LIMIT="64",R9_ME_DEVICE_PTX=str(files["me"]),
                           R9_ME_FULLPEL_LIMIT="64",R9_ME_FULLPEL_PTX=str(files["full"]),
                           R9_RDOQ_CPU_LIB=str(files["lib"]),R9_RDOQ_DEVICE_LIMIT="256",
                           R9_NATIVE_FALLBACK="1",R9_FUSED_LIVE="1",R9_RESIDUAL_LIVE="1",
                           R9_RESIDUAL_CTA="2",R9_RESIDUAL_DEVICE_PTX=str(files["residual"]),
                           R9_RDOQ_VERIFY="1",R9_COST_TRACE="1")
                ivf=output/(name+".ivf")
                log=output/(name+".log")
                with log.open("w") as f:
                    subprocess.run([str(files["svt"]),"-i",str(files[name+"_yuv"]),"-b",str(ivf),
                                    "-w","1920","-h","1080","-n",str(n),"--fps","30",
                                    "--preset",str(preset),"--crf","36","--lp","2"],
                                   env=env,pass_fds=fds,stdout=f,stderr=subprocess.STDOUT,timeout=60,check=True)
                idle()
                pinned(ivf,cfg["files"][name+"_ref"]["sha256"])
                records.append(dict(panel=name,frames=n,**validate(log.read_text(),True)))
                save("RUNNING")
            save("COMPLETE_DIAGNOSTIC")
        except BaseException:
            save("INCOMPLETE");raise
    return 0

if __name__=="__main__":
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest",type=Path)
    ap.add_argument("--output",type=Path)
    ap.add_argument("--preflight",action="store_true")
    ap.add_argument("--self-test",type=Path,nargs=2)
    a=ap.parse_args()
    try:
        if a.self_test:self_test(a.self_test)
        else:
            need(a.manifest and a.output,"manifest/output required")
            sys.exit(run(a.manifest,a.output,a.preflight))
    except (ValueError,OSError,KeyError,subprocess.SubprocessError) as e:
        print("R9_COST_ERROR",e,file=sys.stderr);sys.exit(2)
