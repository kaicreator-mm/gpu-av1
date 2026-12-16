#!/usr/bin/env python3
"""C03 actual multi-GOP ME + residual fused shadow and replacement witness."""
import argparse
import contextlib
import json
from pathlib import Path
import subprocess
import sys
from run_native_r9 import clean_env, gpu_admission, pinned
from verify_owner_cost_r9 import need, fields

def single(log,prefix):
    rows=[x for x in log.splitlines() if x.startswith(prefix)]
    need(len(rows)==1,"record "+prefix)
    return fields(rows[0])

def main(manifest,output):
    cfg=json.loads(manifest.read_text())
    files={}
    for k,v in cfg["files"].items():
        p=Path(v["path"]).resolve(strict=True);pinned(p,v["sha256"]);files[k]=p
    need(set(files)=={"svt","svt_lib","lib","me","full","residual","bbb_yuv","bbb_ref","misty_yuv","misty_ref"},"manifest")
    for panel in ("bbb","misty"):
        need(files[panel+"_yuv"].stat().st_size==180*1920*1080*3//2,"extent")
    with contextlib.ExitStack() as stack:
        fds,reason=gpu_admission(stack)
        if fds is None:
            print("C03_NO_DISPATCH",reason);return 42
        output.mkdir(exist_ok=False)
        records=[]
        def save(status):
            tmp=output/"results.tmp";tmp.write_text(json.dumps(dict(status=status,manifest=cfg,records=records),indent=2)+"\n");tmp.replace(output/"results.json")
        def idle():
            p=subprocess.run(["nvidia-smi","--query-compute-apps=pid","--format=csv,noheader"],capture_output=True,text=True,timeout=5,check=True)
            need(not p.stdout.strip(),"foreign or retained compute")
        try:
            for shadow in (True,False):
                for panel,preset in (("bbb",10),("misty",8)):
                    idle()
                    env=clean_env()
                    env.update(R9_ME_SHARED_FD=str(fds[0]),R9_ME_PROJECT_FD=str(fds[1]),
                        R9_ME_CPU_LIB=str(files["lib"]),R9_ME_BATCH="1",R9_ME_MAP="1",R9_ME_VERIFY=str(int(shadow)),
                        R9_ME_DEVICE_PHYSICAL_LIMIT="64",R9_ME_DEVICE_PTX=str(files["me"]),
                        R9_ME_FULLPEL_LIMIT="64",R9_ME_FULLPEL_PTX=str(files["full"]),
                        R9_RDOQ_CPU_LIB=str(files["lib"]),R9_RDOQ_DEVICE_LIMIT="2048",
                        R9_NATIVE_FALLBACK="1",R9_FUSED_LIVE="1",R9_RESIDUAL_LIVE="1",
                        R9_RESIDUAL_CTA="2",R9_RESIDUAL_DEVICE_PTX=str(files["residual"]),R9_RDOQ_VERIFY=str(int(shadow)))
                    stem=panel+("-shadow" if shadow else "-replacement")
                    ivf=output/(stem+".ivf");log=output/(stem+".log")
                    with log.open("w") as f:
                        subprocess.run([str(files["svt"]),"-i",str(files[panel+"_yuv"]),"-b",str(ivf),"-w","1920","-h","1080","-n","180","--fps","30","--preset",str(preset),"--crf","36","--lp","2"],env=env,pass_fds=fds,stdout=f,stderr=subprocess.STDOUT,timeout=90,check=True)
                    idle();pinned(ivf,cfg["files"][panel+"_ref"]["sha256"])
                    s=log.read_text()
                    c=single(s,"R9_HME_DEVICE mode=physical ");m=single(s,"R9_ME_LIVE ");d=single(s,"R9_RESIDUAL_DEVICE ");l=single(s,"R9_RESIDUAL_LIVE ");f=single(s,"R9_FUSED_LIVE ")
                    need(c["terminal"]==c["failed"]==0 and c["uploads"]==c["retired"],"terminal")
                    need(c["jobs"]==m["hme"]>0 and c["full_jobs"]==m["fullpel"]>0,"actual ME")
                    need(m["hme_checked"]==(m["hme"] if shadow else 0) and m["fullpel_checked"]==(m["fullpel"] if shadow else 0),"ME shadow")
                    need(c["rd_jobs"]==d["jobs"]==l["selected"]==f["selected"]>0 and d["cta"]==2,"actual fused")
                    need(c["rd_coeffs"]==d["coeffs"]==f["coeffs"] and l["checked"]==f["checked"]==(l["selected"] if shadow else 0),"fused shadow")
                    records.append(dict(panel=panel,shadow=shadow,frames=180,ivf_sha256=cfg["files"][panel+"_ref"]["sha256"],owner=c,me=m,residual=l,fused=f))
                    save("RUNNING")
            save("COMPLETE_DIAGNOSTIC")
        except BaseException:
            save("INCOMPLETE");raise
    return 0
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--manifest",required=True,type=Path);ap.add_argument("--output",required=True,type=Path);a=ap.parse_args();sys.exit(main(a.manifest,a.output))
