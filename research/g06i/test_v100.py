#!/usr/bin/env python3
"""Actual HD/continuous CPU vs resident V100 codec; one bounded case/service."""
import argparse,json,os,signal,time
from pathlib import Path
from encode_cli import HERE,guard,build,execute,bounded_gpu,need,sha,NativeCPU,PROFILES
from test_aligned import texture
from codec_aligned import codec
import inter_wire as inter,dc_wire as dc
def anchor_checks(native):
    checks=0
    for n in (32,64):
        for k in range(12):
            src=[(i*17+k*31)%256 for i in range(n*n)]
            pred=[(i*13+k*7)%256 for i in range(n*n)]
            pairs={(dc.dc(q,n),q) for q in (-1023,-63,-1,0,1,1023)}
            err,_,q,r=native.inter_score(n,src,pred,pairs)
            rec=[dc.clip(v+r,0,255) for v in pred]
            expected=(err,q,rec,native.project_coeff(n,src,rec,q))
            need(native.inter_anchor(n,src,pred,pairs)==expected,"fused anchor parity")
            checks+=1
    return checks
def main():
    p=argparse.ArgumentParser();p.add_argument("--work-dir",type=Path,required=True)
    p.add_argument("--case",choices=("hd","continuous"),required=True);p.add_argument("--batch",action="store_true");a=p.parse_args()
    scope=bounded_gpu();need(os.sched_getaffinity(0)=={0},"CPU0")
    initial=guard.gpu_snapshot()
    d=a.work_dir.resolve();d.mkdir(parents=True,exist_ok=False)
    nlib,mlib,cubin=build(d/"build",True,a.batch)
    geom,keys,n=((1920,1088),(0,),2) if a.case=="hd" else ((640,384),(0,4),8)
    native=NativeCPU(nlib,geom,max_frames=PROFILES[geom][3]);checks=anchor_checks(native)
    raw=b"".join(texture(*geom,t) for t in range(n))
    prior=json.loads((HERE/"results"/a.case/"report.json").read_text())
    need(sha(raw)==prior["input_sha256"],"fixture identity")
    # Compare both fast routes with actual archived legacy wire and reconstruction.
    v,y,l,ct=execute(raw,keys,native,mlib)
    need((sha(v),sha(y))==(prior["ivf_sha256"],prior["recon_sha256"]),"legacy CPU output regression")
    print("CPU",a.case,ct["wall_ms"],flush=True)
    before=guard.gpu_snapshot()
    g,z,m,gt=execute(raw,keys,native,mlib,cubin,batch=a.batch)
    need((g,z,m)==(v,y,l),"full actual codec parity")
    need(len(ct["search"])==len(gt["search"])==n-len(keys),"batch count")
    for x,b in zip(ct["search"],gt["search"]):
        need(all(x[k]==b[k] for k in ("source_sha256","reference_sha256","output_sha256")),"actual motion identity")
    chunks=(geom[0]//64*(geom[1]//64)+31)//32 if a.batch else 0
    need(gt["device"]["context_destroyed"] and gt["device"]["launches"]==2*(1+chunks)*(n-len(keys)),"cleanup/launch count")
    after=guard.gpu_snapshot(require_idle=False)
    (d/(a.case+".ivf")).write_bytes(g)
    report=dict(schema="gpu-av1-hd-resident-v1",case=a.case,geometry=geom,frames=n,keys=keys,
        input_sha256=sha(raw),ivf_sha256=sha(g),recon_sha256=sha(z),bytes=len(g),level=l["level"],
        exact=True,batch=a.batch,fused_anchor_checks=checks,cpu=ct,gpu=gt,initial=initial,before=before,after=after,
        resource_scope=scope,native_sha256=sha(nlib.read_bytes()),motion_sha256=sha(mlib.read_bytes()),cubin_sha256=sha(cubin),
        source_head=guard.run(["git","-C",str(guard.REPO),"rev-parse","HEAD"]).stdout.strip(),
        source_tree=guard.run(["git","-C",str(guard.REPO),"rev-parse","HEAD^{tree}"]).stdout.strip(),
        scope="same host single-core CPU vs resident GPU search, one pair per case, explicit fused anchor, exact archived dual-decoded wire; not production throughput")
    (d/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("REPORT",json.dumps(report),flush=True)
    signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
