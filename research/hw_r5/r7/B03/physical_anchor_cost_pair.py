"""Bounded B03 baseline/candidate encoding pair using original wide_persistent.
Two actual 1080p source frames, one A/B pair, same existing motion/score route.
The existing PanelHost owns shared/project guards and host monitoring.
"""
import argparse,hashlib,json,os,sqlite3,sys,time,subprocess
from pathlib import Path
from unittest.mock import patch
from contextlib import nullcontext
from panel_host import PanelHost,gpu_idle,gpu_sample,cgroup
from schedule_portfolio import need
from stream_output import digest_file
from anchor_cost_overlap import candidate_scope
FRAME=1920*1080*3//2
def load(a):
    need(digest_file(a.plan)==a.pin,"plan identity")
    p=json.loads(a.plan.read_text())
    need(p["schema"]=="r7.b03.anchor-cost-pair.v1" and p["order"]==["A","B"] and p["frames"]==2 and p["max_invocations"]==2,"scope")
    need(digest_file(Path(__file__))==p["runner_sha256"],"runner identity")
    need(digest_file(a.manifest)==p["manifest_sha256"],"manifest identity")
    m=json.loads(a.manifest.read_text())
    need(m["source_sha256"]==p["source_sha256"] and m["qindex"]==208,"source strategy")
    for name,sha in p["candidate_files"].items():need(digest_file(Path(__file__).with_name(name))==sha,"candidate identity")
    need(p["prior_pin"]=="6100ce5dff8ad39b6c3a3c70ccd66c592bcaf9a26ca6ccea52a3bb5ddaf5bd71" and p["prior_result_pin"]=="931f05828c9e5170cba2d60b22e70cb9aafb9d1eb77aafbfd332b3e8241ebf69","prior ledger pins")
    for e in [*m["assets"].values(),m["cost_pin"],m["entropy_pin"]]:need(digest_file(Path(e["path"]))==e["sha256"],"asset drift")
    return p,m

def child(a,p,m):
    from wide_persistent import run
    import adaptive_gpu
    from hashlib import sha256
    need(a.arm in p["order"] and os.environ.get("GPU_AV1_PROFILE_STAGES","0")=="0","arm/profile")
    root=Path(m["source"])
    with root.open("rb") as f:raw=f.read(2*FRAME)
    need(len(raw)==2*FRAME and sha256(raw).hexdigest()==p["prefix_sha256"],"source prefix")
    samples=[]
    base=adaptive_gpu.AdaptiveGPU
    class Measured(base):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            try:samples.append(gpu_sample(cgroup()["path"],(1,1024**3)))
            except BaseException as exc:self.close(exc)
        def close(self,primary=None):
            if primary is None:
                try:samples.append(gpu_sample(cgroup()["path"],(1,1024**3)))
                except BaseException as exc:primary=exc
            return super().close(primary)
    fields=("qindex","batch_score","entropy_pin","cost_pin","resident_score","shared_source","compact_prediction","byte_pixels","cpu_projection","motion_trials","anchor_reuse","leaf_reuse","leaf_metadata","stream_ordered_io")
    kw={k:m[k] for k in fields}
    import io
    start=time.monotonic_ns()
    with patch.object(adaptive_gpu,"AdaptiveGPU",Measured), (candidate_scope(correlation=True) if a.arm=="B" else nullcontext()):
        r=run(io.BytesIO(raw),a.out,frames=2,assets=m["assets"],context_info={"r7_b03_arm":a.arm,"formal_authority":False},expected_source_sha256=p["prefix_sha256"],decode_timeout=30,lane_cpu=0,**kw)
    elapsed=time.monotonic_ns()-start
    d=r["context"]["device"];need(r["dual_decoder_exact"] and d["context_destroyed"] and not d["cleanup_errors"],"codec teardown")
    need(samples and all(x["bytes"]<=1024**3 for x in samples),"GPU sample bound")
    gpu_idle()
    if a.arm=="B":
        w=r["context"]["r7_anchor_cost_overlap"]
        need(w["waves"]==d["frontier_batches"] and w["prepared"]==w["reused"]>0 and w["samples"]>0,"CPU cost overlap coverage")
    info=dict(arm=a.arm,wall_ns=elapsed,frames=2,ivf_sha256=r["ivf_sha256"],recon_sha256=r["recon_sha256"],ledger_sha256=r["ledger_sha256"],ordered_io=r["context"]["ordered_io"],overlap=r["context"].get("r7_anchor_cost_overlap"),device_counters={k:d[k] for k in ("frontier_batches","frontier_ac","frontier_groups","launches","upload_bytes","download_bytes")},native_cost=r["context"]["native_cost"],device_bytes=d["device_plus_scratch"],gpu_samples=samples,dual_decoder_exact=True,context_destroyed=True,formal_authority=False)
    with (a.out/"b03.json").open("x") as f:json.dump(info,f,sort_keys=True,allow_nan=False)
    print(json.dumps(info,sort_keys=True),flush=True)

def parent(a,p,m):
    import importlib.util
    need(digest_file(a.witness)==p["witness_sha256"],"witness identity")
    spec=importlib.util.spec_from_file_location("b03_witness",a.witness);w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
    need(digest_file(Path(m["source"]))==p["source_sha256"],"source file identity")
    with sqlite3.connect("file:"+str(a.out.parent/"physical-encode-g1"/"attempts.sqlite")+"?mode=ro",uri=True) as old:
        need(old.execute("SELECT pin FROM plan").fetchall()==[(p["prior_pin"],)] and old.execute("SELECT ordinal,arm,status FROM attempts ORDER BY ordinal").fetchall()==[(0,"A","PASS"),(1,"B","PASS")],"prior B03 pair identity")
    with sqlite3.connect("file:"+str(a.out.parent/"physical-result-g1"/"attempts.sqlite")+"?mode=ro",uri=True) as old:
        need(old.execute("SELECT pin FROM plan").fetchall()==[(p["prior_result_pin"],)] and old.execute("SELECT ordinal,arm,status FROM attempts ORDER BY ordinal").fetchall()==[(0,"A","PASS"),(1,"B","PASS")],"prior result pair identity")
    a.out.mkdir(mode=0o700)
    db=sqlite3.connect(a.out/"attempts.sqlite",isolation_level=None);db.execute("PRAGMA synchronous=FULL")
    db.execute("CREATE TABLE attempts(ordinal INTEGER PRIMARY KEY,arm TEXT,status TEXT,receipt TEXT)")
    db.execute("CREATE TABLE plan(pin TEXT PRIMARY KEY)");db.execute("INSERT INTO plan VALUES(?)",(a.pin,))
    host=PanelHost(w,timeout=90,diagnostic_cpus=(0,))
    results=[]
    with host.lease():
        free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True).strip())
        need(free>=2048,"GPU free margin")
        for i,arm in enumerate(p["order"]):
            host.admit(dict(arm=arm,scope="B03 two-frame same-strategy encode"))
            db.execute("BEGIN IMMEDIATE")
            try:
                need(db.execute("SELECT ordinal,arm,status FROM attempts ORDER BY ordinal").fetchall()==[(j,x,"PASS") for j,x in enumerate(p["order"][:i])],"budget HOLD")
                db.execute("INSERT INTO attempts VALUES(?,?,?,NULL)",(i,arm,"STARTED"));db.commit()
            except BaseException:db.rollback();raise
            out=a.out/arm
            try:
                cmd=[sys.executable,"-B",str(Path(__file__).resolve()),"--plan",str(a.plan),"--pin",a.pin,"--manifest",str(a.manifest),"--witness",str(a.witness),"--out",str(out),"--arm",arm]
                with (a.out/(arm+".log")).open("x") as log:host.invoke(cmd,log)
                rec=json.loads((out/"b03.json").read_text())
                if results:need(all(rec[k]==results[0][k] for k in ("ivf_sha256","recon_sha256","ledger_sha256","device_counters")),"exact output/work drift")
                need(rec["dual_decoder_exact"] and rec["context_destroyed"],"receipt scope")
                db.execute("UPDATE attempts SET status='PASS',receipt=? WHERE ordinal=?",(digest_file(out/"b03.json"),i));results.append(rec)
            except BaseException:
                db.execute("UPDATE attempts SET status='FAIL' WHERE ordinal=?",(i,));raise
        gpu_idle()
    db.close()
    print(json.dumps(dict(status="B03_ANCHOR_COST_GPU_PAIR",results=results,exact=True,wall_ratio=results[0]["wall_ns"]/results[1]["wall_ns"],formal_authority=False),sort_keys=True),flush=True)
def main():
    ap=argparse.ArgumentParser()
    for k in ("plan","manifest","witness","out"):ap.add_argument("--"+k,type=Path,required=True)
    ap.add_argument("--pin",required=True);ap.add_argument("--arm",choices=("A","B"));a=ap.parse_args()
    p,m=load(a)
    if a.arm:child(a,p,m)
    else:parent(a,p,m)
if __name__=="__main__":main()
