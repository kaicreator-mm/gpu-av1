"""One new closed-loop resident candidate against retained exact baseline outputs.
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
FRAME=1920*1080*3//2

def load(a):
    need(digest_file(a.plan)==a.pin,"plan identity")
    p=json.loads(a.plan.read_text())
    need(p["schema"]=="r7.b01.closed-loop.v1" and p["frames"]==2 and p["max_invocations"]==1,"plan scope")
    need(digest_file(Path(__file__))==p["runner_sha256"],"runner identity")
    need(digest_file(a.manifest)==p["manifest_sha256"] and digest_file(a.witness)==p["witness_sha256"],"manifest/witness identity")
    m=json.loads(a.manifest.read_text())
    need(m["source_sha256"]==p["source_sha256"] and m["qindex"]==208,"source strategy")
    for name,digest in p["candidate_files"].items():
        need(digest_file(Path(__file__).with_name(name))==digest,"candidate identity")
    for e in [*m["assets"].values(),m["cost_pin"],m["entropy_pin"],p["cubin"]]:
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
    with patch.object(adaptive_gpu,"AdaptiveGPU",Measured),patch.object(partition_motion_gpu,"PartitionMotionGPU",ChildReuseMotionGPU):
        r=run(io.BytesIO(raw),a.out,frames=2,assets=assets,context_info={"r7_b01_child_reuse":True,"formal_authority":False},expected_source_sha256=p["prefix_sha256"],decode_timeout=30,lane_cpu=0,**kw)
    elapsed=time.monotonic_ns()-start
    d=r["context"]["device"];motion=d["partition_motion_gpu"]
    need(r["dual_decoder_exact"] and d["context_destroyed"] and not d["cleanup_errors"],"codec teardown")
    need(samples and all(x["bytes"]<=1024**3 for x in samples),"GPU sample bound")
    need(motion["integer_strategy"]=="r7_child_reuse" and motion["frames"]==1 and motion["computed_blocks"]==2550 and motion["score_ctas"]==589560 and motion["launches"]==10 and not motion["active"],"motion coverage")
    gpu_idle()
    info=dict(motion=motion,wall_ns=elapsed,frames=2,ivf_sha256=r["ivf_sha256"],recon_sha256=r["recon_sha256"],ledger_sha256=r["ledger_sha256"],device_bytes=d["device_plus_scratch"],gpu_samples=samples,dual_decoder_exact=True,context_destroyed=True,formal_authority=False)
    need(all(info[k]==v for k,v in p["retained_baseline"].items()),"retained baseline exact output drift")
    with (a.out/"b01.json").open("x") as f:json.dump(info,f,sort_keys=True,allow_nan=False)
    print(json.dumps(info,sort_keys=True),flush=True)

def parent(a,p,m):
    import importlib.util
    spec=importlib.util.spec_from_file_location("b01_witness",a.witness);w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
    need(digest_file(Path(m["source"]))==p["source_sha256"],"source file identity")
    with sqlite3.connect("file:"+str(a.out.parent/"actual-pair-g1"/"attempts.sqlite")+"?mode=ro",uri=True) as old:
        need(old.execute("SELECT pin FROM plan").fetchall()==[(p["prior_pair_pin"],)] and old.execute("SELECT ordinal,arm,status FROM attempts ORDER BY ordinal").fetchall()==[(0,"A","PASS"),(1,"B","PASS")],"prior pair identity")
    a.out.mkdir(mode=0o700)
    db=sqlite3.connect(a.out/"attempts.sqlite",isolation_level=None);db.execute("PRAGMA synchronous=FULL")
    db.execute("CREATE TABLE attempts(ordinal INTEGER PRIMARY KEY,arm TEXT,status TEXT,receipt TEXT)")
    db.execute("CREATE TABLE plan(pin TEXT PRIMARY KEY)");db.execute("INSERT INTO plan VALUES(?)",(a.pin,))
    host=PanelHost(w,timeout=90,diagnostic_cpus=(0,))
    with host.lease():
        free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True).strip())
        need(free>=2048,"GPU free margin")
        host.admit(dict(arm="C",scope="B01 one closed-loop resident child reuse encode"))
        db.execute("INSERT INTO attempts VALUES(0,'C','STARTED',NULL)")
        out=a.out/"C"
        try:
            cmd=[sys.executable,"-B",str(Path(__file__).resolve()),"--plan",str(a.plan),"--pin",a.pin,"--manifest",str(a.manifest),"--witness",str(a.witness),"--out",str(out),"--child"]
            with (a.out/"C.log").open("x") as log:host.invoke(cmd,log)
            rec=json.loads((out/"b01.json").read_text())
            need(rec["dual_decoder_exact"] and rec["context_destroyed"],"receipt scope")
            db.execute("UPDATE attempts SET status='PASS',receipt=? WHERE ordinal=0",(digest_file(out/"b01.json"),))
        except BaseException:
            db.execute("UPDATE attempts SET status='FAIL' WHERE ordinal=0");raise
        gpu_idle()
    db.close()
    print(json.dumps(dict(status="B01_CLOSED_LOOP_CANDIDATE",result=rec,exact=True,formal_authority=False),sort_keys=True),flush=True)
def main():
    ap=argparse.ArgumentParser()
    for k in ("plan","manifest","witness","out"):ap.add_argument("--"+k,type=Path,required=True)
    ap.add_argument("--pin",required=True);ap.add_argument("--child",action="store_true");a=ap.parse_args()
    p,m=load(a)
    if a.child:child(a,p,m)
    else:parent(a,p,m)
if __name__=="__main__":main()
