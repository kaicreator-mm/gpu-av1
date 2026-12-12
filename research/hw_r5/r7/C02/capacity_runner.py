"""C02 bounded same-composition two/three-session diagnostic.
Existing PanelHost owns admission and monitor; no new scheduler/lease.
One fresh A/B pair only, no retry after STARTED, no formal authority.
"""
import argparse,json,os,sqlite3,subprocess,sys,time
from pathlib import Path
from unittest.mock import patch
from schedule_portfolio import need,digest
from stream_output import digest_file
from capacity_pipeline import execute,generated_preflight,policy_from
from panel_host import PanelHost,cgroup,gpu_idle,load_witness
import panel_host

def checked(path,sha):
    p=Path(path)
    need(p.is_absolute() and p.resolve()==p and digest_file(p)==sha,"exact source pin")
    return p

def load(a):
    p=json.loads(checked(a.plan,a.pin).read_text())
    need(p["schema"]=="r7.c02.capacity-pair.v1" and p["max_starts"]==2 and p["formal54"]==0 and
        set(p["arms"])=={"A","B"} and p["scope"]=="BBB360_Q208_RESIDENT_ANCHOR_2_VS_3","C02 prospective scope")
    need(p["status"]=="CONTROLLER_DIAGNOSTIC_ADMITTED" and p["c01_terminal"]=="https://github.com/kaicreator-mm/gpu-av1/issues/149#issuecomment-7657725576","C01 scoped predecessor")
    need(digest_file(Path(__file__))==p["runner_sha256"],"runner pin")
    for path,sha in p["files"].items():checked(path,sha)
    r=checked(p["runtime_inventory"]["path"],p["runtime_inventory"]["sha256"])
    inventory=json.loads(r.read_text())
    root=r.parent/"source"
    need(all(digest_file(root/k)==v for k,v in inventory["files"].items()),"inherited runtime drift")
    arm=p["arms"][a.arm];n=2 if a.arm=="A" else 3
    need(arm["sessions"]==n and os.sched_getaffinity(0)==set(range(n)),"exact capacity CPU affinity")
    checked(arm["manifest"],arm["manifest_sha256"]);policy_from(p["composition"],p["composition_sha256"])
    return p,arm,n

def child(a,p,arm,n):
    need(a.parent==os.getppid() and a.parent>1,"admitted parent only")
    root=Path(p["output"]);run=root/a.arm
    with sqlite3.connect((root/"attempts.sqlite").as_uri()+"?mode=ro",uri=True) as db:
        need(db.execute("SELECT status FROM attempts WHERE arm=?",(a.arm,)).fetchone()==("STARTED",),"durable reservation required")
    result=execute(Path(arm["manifest"]),arm["manifest_sha256"],Path(p["composition"]),p["composition_sha256"],run/"encode",
        authorize=lambda m,c:m==arm["manifest_sha256"] and c==p["composition_sha256"])
    need(result["dual_decoder_exact"] is True and result["product_qualified"] is False,"actual seal")

def parent(a,p,arm,n):
    from runner import sample_extension,summarize
    from collect import collect
    from gpu_av1_cli import read_config
    from wide_pipeline import exclusive_json
    m=read_config(arm["manifest"],arm["manifest_sha256"])
    _,lineage,placement,_=generated_preflight(m)
    need(placement==arm["placement"] and lineage["gop_placement"]["caps"]==m["placement"]["caps"],"exact generated placement")
    root=Path(p["output"]);root.mkdir(mode=0o700,exist_ok=True);run=root/a.arm
    host=PanelHost(load_witness(p["witness"]["path"]),timeout=1500,diagnostic_cpus=tuple(range(n)),scoped_long_frames=360,gpu_budget=(n,n<<30))
    with host.lease():
        free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True).strip())<<20
        caps=m["placement"]["caps"]
        need(caps["device_bytes"]+caps["scratch_bytes"]+(1<<30)<=free and caps["pinned_bytes"]==n*3207384 and caps["host_bytes"]<=cgroup()["memory_max"],"live capacity envelope")
        host.admit(dict(arm=a.arm,cli_manifest_id=digest(m),scope=p["scope"]))
        db=sqlite3.connect(root/"attempts.sqlite",isolation_level=None)
        try:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("CREATE TABLE IF NOT EXISTS authority(pin TEXT PRIMARY KEY)")
            db.execute("CREATE TABLE IF NOT EXISTS attempts(arm TEXT PRIMARY KEY,status TEXT,receipt TEXT)")
            db.execute("BEGIN IMMEDIATE")
            db.execute("INSERT OR IGNORE INTO authority VALUES(?)",(a.pin,))
            need(db.execute("SELECT pin FROM authority").fetchall()==[(a.pin,)],"ledger authority")
            rows=db.execute("SELECT arm,status FROM attempts ORDER BY arm").fetchall()
            need(rows==([] if a.arm=="A" else [("A","PASS")]),"pair budget and predecessor")
            run.mkdir(mode=0o700)
            db.execute("INSERT INTO attempts VALUES(?,'STARTED',NULL)",(a.arm,));db.execute("COMMIT")
            try:
                cmd=[sys.executable,"-B",str(Path(__file__).resolve()),"--plan",a.plan,"--pin",a.pin,"--arm",a.arm,"--parent",str(os.getpid())]
                original=panel_host.gpu_sample
                start=time.monotonic_ns()
                with patch.object(panel_host,"gpu_sample",lambda path,budget:sample_extension(original,path,budget)):
                    with (run/"encode.log").open("x") as log:host.invoke(cmd,log)
                elapsed=time.monotonic_ns()-start
                r=collect(run,Path(arm["manifest"]),"BBB360",a.arm,arm["manifest_sha256"])
                resource=json.loads((run/"encode.resource.json").read_text())
                need(r["strict_no_active_swap"] and elapsed>=r["encode_merge_ns"],"strict actual resource and service timing")
                r.update(status="SCOPED_C02_INVOCATION_RECEIPT",service_ns=elapsed,
                    telemetry=summarize(resource["gpu_window"]["samples"],n),resource_pass=True,released=True,
                    dual_decode_exact=True,runtime_pins_sha256=digest(dict(runtime=p["runtime_inventory"],files=p["files"])),
                    composition_sha256=p["composition_sha256"],formal_authority=False)
                r["unknown"].pop("service_ns",None);r["unknown"].pop("cpu_utilization",None);r["unknown"].pop("gpu_utilization",None)
                gpu_idle()
                exclusive_json(run/"receipt.json",r)
                db.execute("UPDATE attempts SET status='PASS',receipt=? WHERE arm=?",(digest_file(run/"receipt.json"),a.arm))
                print(json.dumps(dict(arm=a.arm,service_ns=elapsed,encode_ns=r["encode_merge_ns"],service_fps=360e9/elapsed,
                    ivf_sha256=r["ivf_sha256"],recon_sha256=r["recon_sha256"],semantic_ledger_sha256=r["semantic_ledger_sha256"],
                    telemetry=r["telemetry"],receipt_sha256=digest_file(run/"receipt.json"),formal_authority=False),sort_keys=True),flush=True)
            except BaseException:
                db.execute("UPDATE attempts SET status='FAIL' WHERE arm=?",(a.arm,));raise
        finally:db.close()

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--plan",required=True);ap.add_argument("--pin",required=True)
    ap.add_argument("--arm",choices=("A","B"),required=True);ap.add_argument("--parent",type=int)
    a=ap.parse_args();p,arm,n=load(a)
    if a.parent is None:parent(a,p,arm,n)
    else:child(a,p,arm,n)
if __name__=="__main__":main()
