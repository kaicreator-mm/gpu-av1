"""Resident-only C01 successor candidate; not authorized by the original budget.
No baseline rerun, no standalone kernel rerun, no formal or product authority.
"""
import argparse,io,json,os,sqlite3,subprocess,sys,time
from pathlib import Path
from unittest.mock import patch
from hashlib import sha256
from panel_host import PanelHost,gpu_idle,gpu_sample,cgroup
from schedule_portfolio import need
from stream_output import digest_file
from r7_child_motion import ChildReuseMotionGPU
from candidate_scope import run_candidate
FRAME=1920*1080*3//2

def load(a):
    need(digest_file(a.plan)==a.pin,"plan identity")
    p=json.loads(a.plan.read_text())
    need(p["schema"]=="r7.c01.resident-anchor.v1" and p["frames"]==2 and p["max_invocations"]==1,"plan scope")
    need(p.get("prospective_budget_authorized") is True and isinstance(p.get("owner_authority"),str) and p["owner_authority"].startswith("https://github.com/kaicreator-mm/gpu-av1/issues/28#issuecomment-"),"prospective owner budget required")
    need(p.get("formal54")==0 and p.get("cumulative_max_starts")==3 and p.get("review_required") is True,"amendment scope")
    need(digest_file(Path(__file__))==p["runner_sha256"],"runner identity")
    need(digest_file(a.manifest)==p["manifest_sha256"] and digest_file(a.witness)==p["witness_sha256"],"manifest/witness identity")
    m=json.loads(a.manifest.read_text())
    need(m["source_sha256"]==p["source_sha256"] and m["qindex"]==208,"source strategy")
    for name,digest in p["candidate_files"].items():
        need(digest_file(Path(name))==digest,"candidate identity")
    for e in [*m["assets"].values(),m["cost_pin"],m["entropy_pin"],p["cubin"],p["packed"]]:
        need(digest_file(Path(e["path"]))==e["sha256"],"asset identity")
    return p,m

def child(a,p,m):
    from wide_persistent import run
    import adaptive_gpu,partition_motion_gpu
    need(os.environ.get("GPU_AV1_PROFILE_STAGES","0")=="0","profile scope")
    with Path(m["source"]).open("rb") as f:raw=f.read(2*FRAME)
    need(len(raw)==2*FRAME and sha256(raw).hexdigest()==p["prefix_sha256"],"source prefix")
    samples=[]
    base=adaptive_gpu.AdaptiveGPU
    class Measured(base):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            try:
                need(isinstance(self.partition_motion_gpu,ChildReuseMotionGPU),"motion provider identity")
                samples.append(gpu_sample(cgroup()["path"],(1,1024**3)))
            except BaseException as exc:self.close(exc);raise
        def close(self,primary=None):
            if primary is None:
                try:samples.append(gpu_sample(cgroup()["path"],(1,1024**3)))
                except BaseException as exc:primary=exc
            return super().close(primary)
    fields=("qindex","batch_score","entropy_pin","cost_pin","resident_score","shared_source","compact_prediction","byte_pixels","cpu_projection","motion_trials","anchor_reuse","leaf_reuse","leaf_metadata","stream_ordered_io")
    kw={k:m[k] for k in fields}
    assets=dict(m["assets"],cubin=p["cubin"])
    start=time.monotonic_ns()
    with patch.object(adaptive_gpu,"AdaptiveGPU",Measured):
        r=run_candidate(io.BytesIO(raw),a.out,double_io=False,deferred=True,hybrid=False,prepared=True,queued_result=True,packed_pin=p["packed"],correlation=False,anchor_cost=True,anchor_correlation=True,child_motion=True,frames=2,assets=assets,context_info={"r7_c01_resident_anchor":True,"formal_authority":False},expected_source_sha256=p["prefix_sha256"],decode_timeout=30,lane_cpu=0,**kw)
    elapsed=time.monotonic_ns()-start
    d=r["context"]["device"];motion=d["partition_motion_gpu"]
    need(r["dual_decoder_exact"] and d["context_destroyed"] and not d["cleanup_errors"],"codec teardown")
    need(samples and all(x["bytes"]<=1024**3 for x in samples),"GPU sample bound")
    need(motion["integer_strategy"]=="r7_child_reuse" and motion["frames"]==1 and motion["computed_blocks"]==2550 and motion["score_ctas"]==589560 and motion["launches"]==10 and not motion["active"],"motion coverage")
    wave=d["score_scheduler"];io_stats=r["context"]["ordered_io"];anchor=r["context"]["native_anchor"];cost=r["context"]["r7_anchor_cost_overlap"]
    need(wave["enqueued"]==wave["collected"]==wave["waves"] and not wave["outstanding"] and wave["state"]=="ready","wave retirement")
    need("hybrid" not in wave and wave["dispatches"]=={"cuda.sm70.resident_source":wave["waves"]} and wave["groups"]==10685 and wave["candidates"]==16285,"resident-only work accounting")
    need(io_stats["queued_downloads"]==d["frontier_batches"]==wave["waves"],"event and DMA retirement")
    need(cost["samples"]>0 and 0<=cost["bracketed_first_costs"]<=cost["samples"],"anchor correlation accounting")
    need(anchor["packed_inter_calls"]==anchor["inter_calls"]>0 and cost["prepared"]==cost["reused"]>0,"anchor/cost coverage")
    gpu_idle()
    info=dict(wave=wave,ordered_io=io_stats,anchor=anchor,cost=cost,launches=d["launches"],frame_epoch=d["frame_epoch"],buffer_transaction=d["buffer_transaction"],motion=motion,wall_ns=elapsed,frames=2,ivf_sha256=r["ivf_sha256"],recon_sha256=r["recon_sha256"],ledger_sha256=r["ledger_sha256"],device_bytes=d["device_plus_scratch"],gpu_samples=samples,dual_decoder_exact=True,context_destroyed=True,formal_authority=False)
    need(all(info[k]==v for k,v in p["retained_baseline"].items()),"retained baseline exact output drift")
    with (a.out/"c01.json").open("x") as f:json.dump(info,f,sort_keys=True,allow_nan=False)
    print(json.dumps(info,sort_keys=True),flush=True)

def prior_attempts(p):
    expected=[[],[(0,"C","FAIL",None)],[(0,"C","PASS","0169b34679ae76bcbc00f8f7f8e3386d3bee6310825408c03f5478604703c02e")]]
    need(len(p["prior_ledgers"])==3,"prior ledger extent")
    for i,(ref,rows) in enumerate(zip(p["prior_ledgers"],expected,strict=True),1):
        path=Path(ref["path"])
        need(path.parent.name==f"integrated-g{i}" and digest_file(path)==ref["sha256"],"prior ledger identity")
        with sqlite3.connect(path.resolve().as_uri()+"?mode=ro",uri=True) as db:
            need(db.execute("SELECT ordinal,arm,status,receipt FROM attempts ORDER BY ordinal").fetchall()==rows,"prior actual starts")
    return 2

def review_pin(a):
    # Controller must read back the actual independent comment from GitHub,
    # then materialize a pinned record. A local JSON is not independent authority.
    need(a.review is not None and a.review_pin is not None and digest_file(a.review)==a.review_pin,"independent amendment receipt required")
    r=json.loads(a.review.read_text())
    need(r.get("plan_sha256")==a.pin and r.get("disposition")=="ACCEPT_SCOPED" and r.get("role")=="INDEPENDENT_NON_IMPLEMENTER" and r.get("formal_authority") is False and isinstance(r.get("github_comment"),str) and r["github_comment"].startswith("https://github.com/kaicreator-mm/gpu-av1/issues/"),"independent amendment receipt scope")

def parent(a,p,m):
    import importlib.util
    spec=importlib.util.spec_from_file_location("b01_witness",a.witness);w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
    need(digest_file(Path(m["source"]))==p["source_sha256"],"source file identity")
    for e in p["predecessor_receipts"]:
        need(digest_file(Path(e["path"]))==e["sha256"],"predecessor receipt identity")
    need(prior_attempts(p)==2 and a.out.resolve()==Path(p["output"]).resolve(),"fixed successor output and cumulative starts")
    a.out.mkdir(mode=0o700)
    db=sqlite3.connect(a.out/"attempts.sqlite",isolation_level=None);db.execute("PRAGMA synchronous=FULL")
    db.execute("CREATE TABLE attempts(ordinal INTEGER PRIMARY KEY,arm TEXT,status TEXT,receipt TEXT)")
    db.execute("CREATE TABLE plan(pin TEXT PRIMARY KEY)");db.execute("INSERT INTO plan VALUES(?)",(a.pin,))
    host=PanelHost(w,timeout=90,diagnostic_cpus=(0,))
    with host.lease():
        need(prior_attempts(p)==2,"prior budget changed")
        free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True).strip())
        need(free>=2048,"GPU free margin")
        host.admit(dict(arm="C",scope="C01 prospective resident-only independent anchor-cost successor"))
        db.execute("INSERT INTO attempts VALUES(0,'C','STARTED',NULL)")
        out=a.out/"C"
        try:
            cmd=[sys.executable,"-B",str(Path(__file__).resolve()),"--plan",str(a.plan),"--pin",a.pin,"--manifest",str(a.manifest),"--witness",str(a.witness),"--out",str(out),"--review",str(a.review),"--review-pin",a.review_pin,"--child"]
            with (a.out/"C.log").open("x") as log:host.invoke(cmd,log)
            rec=json.loads((out/"c01.json").read_text())
            need(rec["dual_decoder_exact"] and rec["context_destroyed"],"receipt scope")
            db.execute("UPDATE attempts SET status='PASS',receipt=? WHERE ordinal=0",(digest_file(out/"c01.json"),))
        except BaseException:
            db.execute("UPDATE attempts SET status='FAIL' WHERE ordinal=0");raise
        gpu_idle()
    db.close()
    print(json.dumps(dict(status="C01_RESIDENT_ANCHOR_CANDIDATE",result=rec,exact=True,formal_authority=False),sort_keys=True),flush=True)
def main():
    ap=argparse.ArgumentParser()
    for k in ("plan","manifest","witness","out"):ap.add_argument("--"+k,type=Path,required=True)
    ap.add_argument("--review",type=Path);ap.add_argument("--review-pin");ap.add_argument("--pin",required=True);ap.add_argument("--child",action="store_true");a=ap.parse_args()
    p,m=load(a)
    review_pin(a)
    if a.child:child(a,p,m)
    else:parent(a,p,m)
if __name__=="__main__":main()
