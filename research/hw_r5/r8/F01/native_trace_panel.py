"""Targeted native trace qualification observation; no product or formal authority."""
import fcntl,hashlib,json,os,subprocess,sys
from pathlib import Path
from contextlib import contextmanager
import panel_host
from schedule_portfolio import need

def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

@contextmanager
def queued_exclusive(shared=panel_host.SHARED,project=panel_host.PROJECT):
    # Same two existing inode locks as PanelHost, but no release/reacquire
    # gap between waiting for the shared lock and actual admission.
    with Path(shared).open("r+") as a,Path(project).open("r+") as b:
        print("WAIT_EXISTING_SHARED_LEASE",flush=True)
        fcntl.flock(a,fcntl.LOCK_EX)
        fcntl.flock(b,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for f,p in ((a,shared),(b,project)):
            st=os.fstat(f.fileno());now=os.stat(p)
            need((st.st_dev,st.st_ino)==(now.st_dev,now.st_ino),"lease inode drift")
        yield

def read_trace(path):
    rows={}
    for line in Path(path).read_text().splitlines():
        if line.startswith("TRACE_"):
            k,*v=line.split();rows.setdefault(k,[]).append(list(map(int,v)))
    return rows

def analyze(t,m):
    need(len(t["TRACE_ANCHOR"])==len(t["TRACE_GPU_TOTAL"])==1,"trace anchor/accounting")
    lo,hi=t["TRACE_ANCHOR"][0];count,omitted=t["TRACE_GPU_TOTAL"][0]
    need(hi>=lo and count==len(t["TRACE_GPU"])==m["launches"] and omitted==0,"complete kernel observation")
    req={r[0]:r[1:] for r in t["TRACE_REQ"]}
    plans={r[0]:r[1:] for r in t["TRACE_PLAN"]}
    groups={r[0]:r[1:] for r in t["TRACE_GROUP"]}
    windows={tuple(r[:3]) for r in t["TRACE_WINDOW"]}
    need(len(req)==len(t["TRACE_REQ"])==len(plans)==len(t["TRACE_PLAN"])==m["requests"],"unique generated receipt/request identity")
    need(set(req)==set(plans) and len(groups)==len(t["TRACE_GROUP"])==m["groups"],"group/plan identity")
    need(all(tuple(r[:3]) in windows for r in req.values()),"codec frontier identity")
    flat=[j for g in groups.values() for j in g[2:]]
    need(len(flat)==len(req) and set(flat)==set(req),"fused request conservation")
    for p in plans.values():
        c,d,proof,retired,h2d,d2h,upload,assets=p
        need(c==2 and d==2+upload and proof==4+upload and retired==5+upload+assets and h2d>0 and d2h>0,"actual generated receipt")
    refs={tuple(r[:2]):r[2:] for r in t["TRACE_REF"]}
    frames={tuple(r[:2]):r[2:] for r in t["TRACE_FRAME"]}
    expected={(g,i) for g in (0,4,8) for i in range(4)}
    need(set(refs)==set(frames)==expected and all(r[0]==int(k[1]>0) and r[1]==1920*1080*3//2 for k,r in refs.items()),"actual previous reconstruction identity")
    need(all(r[0]==r[1] for k,r in frames.items() if k[1]>0),"ordered normative retirement")
    # Only count actual RD/intra RD/entropy/reconstruction body intervals,
    # excluding provider calls, waits and publication I/O. Only distinct
    # GOP owner vs request. Event bracket uncertainty + 5us guard for
    # float elapsed resolution/record overhead; not literal SM occupancy.
    cpu=[r for r in t["TRACE_CPU"] if r[4] in (1,2,3,5) and r[7]>r[6]]
    covered=[];pairs=0
    for gid,ordinal,a,b in t["TRACE_GPU"]:
        need(gid in groups and a<=b,"kernel identity")
        owners={req[j][0] for j in groups[gid][2:]}
        start=hi+a+5000;end=lo+b-5000
        if end<=start:continue
        for g,i,w,task,stage,commit,x,y in cpu:
            if g in owners:continue
            u,v=max(x,start),min(y,end)
            if v>u:covered.append((u,v));pairs+=1
    covered.sort();total=0;last=0
    for a,b in covered:
        a=max(a,last)
        if b>a:total+=b-a;last=b
    return dict(requests=len(req),generated_receipts=len(plans),groups=len(groups),kernels=count,codec_frames=len(frames),reference_imports=9,anchor_bracket_ns=hi-lo,cross_gop_correlated_event_bracket_overlap_ns=total,intersection_count=pairs,scope="timing-event bracketed physical kernels vs actual distinct GOP CPU codec bodies, conservative anchor interval; not SM occupancy or exact kernel active time")

def run(path,pin):
    need(sha(path)==pin,"plan identity");p=json.loads(Path(path).read_text())
    need(p["source_head"]=="12ad8d2af01105be3a294a15a82e049859473672" and p["formal_authority"] is False,"scope")
    def asset(k):
        a=p[k];q=Path(a["path"]);need(q.is_absolute() and q.resolve()==q and sha(q)==a["sha256"],k);return q
    panel_host.exclusive=queued_exclusive
    # Wait on same existing shared lease; then fresh admission and pinning
    # inside that same lock, never preempt or begin encoding on contention.
    host=panel_host.PanelHost(panel_host.load_witness(asset("witness")),timeout=120,diagnostic_cpus=(0,1,2))
    root=Path(p["output"]);need(not root.exists(),"no replay")
    with host.lease():
        need(asset("runner")==Path(__file__).resolve(),"runner")
        exe,alg,source,cubin,ivf,recon=map(asset,("binary","algorithm","source","cubin","cpu_ivf","cpu_recon"))
        root.mkdir(mode=0o700);host.admit(dict(scope="R8_F01_NATIVE_TRACE",frames=12,gop=4))
        with (root/"trace.log").open("x") as log:host.invoke([str(exe),"encode-numeric-gop-wide-stream",str(alg),str(source),str(root/"gpu"),"12","1920","1080","3","4",str(cubin)],log)
        panel_host.gpu_idle()
    m=json.loads((root/"gpu/continuous-numeric-metrics.json").read_text())
    r=json.loads((root/"trace.resource.json").read_text())
    need(r["status"]=="SCOPED_RESOURCE_PASS" and r["window"]["swap_in_pages"]==r["window"]["swap_out_pages"]==0,"strict resource")
    need(sha(root/"gpu/encoded.ivf")==sha(ivf) and sha(root/"gpu/recon.yuv")==sha(recon),"same work exact CPU output")
    for dec in ("libdav1d","libaom-av1"):
        target=root/(dec+".yuv")
        subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v",dec,"-i",str(root/"gpu/encoded.ivf"),"-pix_fmt","yuv420p","-f","rawvideo",str(target)],check=True,timeout=30)
        need(sha(target)==sha(recon),"fresh dual decode");target.unlink()
    analysis=analyze(read_trace(root/"trace.log"),m)
    status="TRACE_OBSERVED_POSITIVE" if analysis["cross_gop_correlated_event_bracket_overlap_ns"]>0 else "TRACE_OVERLAP_UNRESOLVED"
    report=dict(status=status,trace=analysis,metrics=m,cpu_ivf_sha256=sha(ivf),cpu_recon_sha256=sha(recon),dual_decode_exact=True,formal_authority=False,resource_sha256=sha(root/"trace.resource.json"),log_sha256=sha(root/"trace.log"))
    with (root/"report.json").open("x") as f:json.dump(report,f,sort_keys=True)
    print(status,flush=True)
if __name__=="__main__":run(*sys.argv[1:])
