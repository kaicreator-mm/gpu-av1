"""Bounded physical owner for the current R8 rolling-motion pipeline.
Reuse PanelHost, native placement and existing GOP worker/sink.
One 360-frame capacity pair; no reset of R7 charges or formal authority.
"""
import argparse,json,os,sqlite3,subprocess,sys,time
from pathlib import Path
from unittest.mock import patch
from schedule_portfolio import need,digest
from stream_output import digest_file
from panel_host import PanelHost,load_witness,cgroup,check_limits,gpu_idle
import panel_host
from rolling_capacity import prepare_window,execute,policy

def pin(ref):
    p=Path(ref["path"]);need(p.is_absolute() and p.resolve()==p and digest_file(p)==ref["sha256"],"asset identity")
    return p

def load(a):
    p=json.loads(pin(dict(path=a.plan,sha256=a.pin)).read_text())
    need(p["schema"]=="r8.e01.rolling-capacity.v1" and p["frames"]==360 and
         p["lanes"]==[2,3] and p["new_starts"]==2 and p["inherited_charged"]==1
         and p["formal54"]==0,"capacity scope")
    need(pin(p["runner"])==Path(__file__).resolve(),"runner identity")
    for ref in (p["source"],p["composition"],p["threshold"],p["witness"],*p["templates"].values(),p["prior_ledger"]):pin(ref)
    with sqlite3.connect(pin(p["prior_ledger"]).as_uri()+"?mode=ro",uri=True) as db:
        need(db.execute("SELECT arm,status FROM attempts ORDER BY arm").fetchall()==[("A","FAIL")],"prior charged capacity attempt")
    n=a.lanes;template=p["templates"][str(n)]
    placement,context,m=prepare_window(template,frames=360,source_sha256=p["source"]["sha256"],composition_pin=p["composition"])
    need(m["gpu_sessions"]==n and os.sched_getaffinity(0)==set(range(n)),"exact lane affinity")
    comp,selected=policy(p["composition"],p["threshold"])
    caps=context["input_lineage"]["gop_placement"]["caps"]
    need(caps["pinned_bytes"]==n*3207384 and placement["placements"]==([0,1,0] if n==2 else [0,1,2]),"native plan")
    return p,template,placement,selected,caps

def aggregate(folder,placement,selected,n):
    report=json.loads((folder/"report.json").read_text());c=report["context"]
    need(report["frames"]==360 and report["dual_decoder_exact"] and not report["product_qualified"]
         and c["plan"]==placement and c["r7_capacity_policy"]==selected and c["r8_combined_resident"]
         and c["peak_inflight_gops"]==n and c["completed_window"]["peak_spooled_gops"]<=n+1,"whole stream retirement")
    fields=("waves","groups","candidates","plan_ns","enqueue_ns","collect_ns")
    totals={k:0 for k in fields};avoided=0;prepared=0
    outputs=[]
    for i in range(3):
        x=json.loads((folder/f"gop-{i:05d}.json").read_text());q=x["report"]["context"];d=q["device"]
        from rolling_capacity import verify_resident
        verify_resident(q,x["job"],selected)
        for k in fields:totals[k]+=d["score_scheduler"][k]
        avoided+=q["r8_resident_lookahead"]["avoided_submissions"]
        prepared+=q["r8_dc_prepare"]["pairs"]
        outputs.append({k:x["report"][k] for k in ("ivf_sha256","recon_sha256","ledger_sha256")})
    need(digest_file(folder/"selected.ivf")==report["ivf_sha256"],"whole selected output")
    return dict(frames=360,gop=120,lanes=n,encode_ns=c["wall_ns"],fps=360e9/c["wall_ns"],
                wave=totals,avoided=avoided,prepared=prepared,outputs=outputs,
                ivf_sha256=report["ivf_sha256"],recon_sha256=report["recon_sha256"],
                raw_report_sha256=digest_file(folder/"report.json"),formal_authority=False)

def main(a):
    p,template,placement,selected,caps=load(a);n=a.lanes
    if a.check:
        print(json.dumps(dict(status="PREFLIGHT_ONLY",lanes=n,placement=placement,caps=caps,policy=selected,dispatch=False),sort_keys=True));return
    root=Path(p["output"]);root.mkdir(mode=0o700,exist_ok=True);out=root/str(n)
    if a.parent is not None:
        need(out.is_dir() and not (out/"encode").exists(),"private output extent")
        need(a.parent==os.getppid() and a.parent>1,"owning supervisor")
        with sqlite3.connect((root/"attempts.sqlite").as_uri()+"?mode=ro",uri=True) as db:
            need(db.execute("SELECT status FROM attempts WHERE lanes=?",(n,)).fetchone()==("STARTED",),"durable reservation")
        execute(template_pin=template,frames=360,source_sha256=p["source"]["sha256"],source=p["source"]["path"],out=out/"encode",
                composition_pin=p["composition"],threshold_pin=p["threshold"],
                authorize=lambda actual,ctx:actual==placement and ctx["r7_capacity_policy"]==selected)
        return
    need(not out.exists(),"no replay")
    check_limits(cgroup(),cpus=tuple(range(n)))
    host=PanelHost(load_witness(p["witness"]["path"]),timeout=1500,diagnostic_cpus=tuple(range(n)),
                   scoped_long_frames=360,gpu_budget=(n,n<<30))
    with host.lease(),sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
        free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True,timeout=5).strip())<<20
        need(caps["device_bytes"]+caps["scratch_bytes"]+(1<<30)<=free and caps["host_bytes"]<=cgroup()["memory_max"],"live capacity")
        host.admit(dict(scope="R8_ROLLING_BBB360",lanes=n))
        db.execute("PRAGMA synchronous=FULL")
        db.execute("CREATE TABLE IF NOT EXISTS authority(pin TEXT PRIMARY KEY)")
        db.execute("INSERT OR IGNORE INTO authority VALUES(?)",(a.pin,))
        need(db.execute("SELECT pin FROM authority").fetchall()==[(a.pin,)],"ledger identity")
        db.execute("CREATE TABLE IF NOT EXISTS attempts(lanes INTEGER PRIMARY KEY,status TEXT)")
        need(db.execute("SELECT lanes,status FROM attempts ORDER BY lanes").fetchall()==([] if n==2 else [(2,"PASS")]),"bounded sequence")
        out.mkdir(mode=0o700);db.execute("INSERT INTO attempts VALUES(?,'STARTED')",(n,))
        original=panel_host.gpu_sample
        def sample(path,budget):
            q=original(path,budget)
            raw=subprocess.check_output(["nvidia-smi","--query-gpu=utilization.gpu,memory.used","--format=csv,noheader,nounits"],text=True,timeout=3)
            u,mem=map(int,raw.strip().split(","));return dict(q,gpu_percent=u,memory_mib=mem)
        try:
            t=time.monotonic_ns()
            cmd=[sys.executable,"-B",str(Path(__file__).resolve()),"--plan",a.plan,"--pin",a.pin,"--lanes",str(n),"--parent",str(os.getpid())]
            with patch.object(panel_host,"gpu_sample",sample), (out/"encode.log").open("x") as log:host.invoke(cmd,log)
            elapsed=time.monotonic_ns()-t;gpu_idle()
            res=json.loads((out/"encode.resource.json").read_text())
            need(res["status"]=="SCOPED_RESOURCE_PASS" and res["window"]["swap_out_pages"]==0 and res["after"]["swap_current"]==0,"resource completion")
            r=aggregate(out/"encode",placement,selected,n)
            samples=[q for q in res["gpu_window"]["samples"] if q["processes"]]
            need(samples and elapsed>=r["encode_ns"],"actual timing")
            r.update(service_ns=elapsed,service_fps=360e9/elapsed,
                     mean_sampled_gpu_percent=sum(q["gpu_percent"] for q in samples)/len(samples),
                     peak_sampled_gpu_percent=max(q["gpu_percent"] for q in samples),
                     peak_gpu_bytes=res["gpu_window"]["peak_bytes"],resource_sha256=digest_file(out/"encode.resource.json"))
            if n==3:
                b=json.loads((root/"2"/"report.json").read_text())
                need(all(r[k]==b[k] for k in ("ivf_sha256","recon_sha256","outputs","prepared")),"same-work capacity")
                r["ratio_to_2"]=r["fps"]/b["fps"]
            with (out/"report.json").open("x") as f:json.dump(r,f,sort_keys=True)
            db.execute("UPDATE attempts SET status='PASS' WHERE lanes=?",(n,))
            # The durable report and ledger are the completion interface.
            # Do not write to the transient SSH stdout after committing PASS:
            # a disconnected observer must not turn a completed encode into FAIL.
        except BaseException:
            db.execute("UPDATE attempts SET status='FAIL' WHERE lanes=?",(n,));raise

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--plan",required=True);ap.add_argument("--pin",required=True)
    ap.add_argument("--lanes",type=int,choices=(2,3),required=True);ap.add_argument("--check",action="store_true");ap.add_argument("--parent",type=int)
    main(ap.parse_args())
