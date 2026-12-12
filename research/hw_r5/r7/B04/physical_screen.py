"""Bounded B04 content-sensitive motion screening, actual matched tuning sources."""
import argparse,hashlib,io,json,math,os,sqlite3,subprocess,sys,time
from pathlib import Path
from unittest.mock import patch
from contextlib import nullcontext
from panel_host import PanelHost,gpu_idle,gpu_sample,cgroup
from schedule_portfolio import need
from stream_output import digest_file
from candidate_entry import run_candidate
from r7_child_motion import ChildReuseMotionGPU
FRAME=1920*1080*3//2
FIELDS=("qindex","batch_score","entropy_pin","cost_pin","resident_score","shared_source","compact_prediction","byte_pixels","cpu_projection","motion_trials","anchor_reuse","leaf_reuse","leaf_metadata","stream_ordered_io")

def load(a):
    need(digest_file(a.plan)==a.pin,"plan identity")
    p=json.loads(a.plan.read_text())
    need(p["schema"]=="r7.b04.screen.v1" and p["order"]==["BBB-B","Bigora-A","Bigora-B"] and p["frames"]==2 and p["max_invocations"]==3,"plan scope")
    need(digest_file(Path(__file__))==p["runner_sha256"] and digest_file(a.witness)==p["witness_sha256"],"runner/witness identity")
    for path,d in p["files"].items():need(digest_file(Path(path))==d,"candidate pin")
    for item in p["sources"].values():
        need(digest_file(Path(item["manifest"]))==item["manifest_sha256"],"manifest identity")
        m=json.loads(Path(item["manifest"]).read_text())
        need(m["source_sha256"]==item["source_sha256"] and m["qindex"]==208,"source policy")
        for e in [*m["assets"].values(),m["cost_pin"],m["entropy_pin"],p["cubin"]]:
            need(digest_file(Path(e["path"]))==e["sha256"],"asset identity")
    return p

def raw_source(item,m):
    with Path(m["source"]).open("rb") as f:raw=f.read(2*FRAME)
    need(len(raw)==2*FRAME and hashlib.sha256(raw).hexdigest()==item["prefix_sha256"],"source prefix")
    return raw

def quality(raw,path,m,recon_sha,ledger):
    b=subprocess.check_output([m["assets"]["ffmpeg"]["path"],"-nostdin","-v","error","-xerror","-threads","1","-c:v","libdav1d","-i",str(path),"-map","0:v:0","-pix_fmt","yuv420p","-fps_mode","passthrough","-f","rawvideo","-"],timeout=30)
    need(len(b)==len(raw)==2*FRAME and hashlib.sha256(b).hexdigest()==recon_sha,"quality recon identity")
    rows=[json.loads(x) for x in ledger.read_text().splitlines()]
    need(len(rows)==2,"ledger extent")
    out=[]
    for i,r in enumerate(rows):
        u=raw[i*FRAME:(i+1)*FRAME];v=b[i*FRAME:(i+1)*FRAME]
        need(hashlib.sha256(v).hexdigest()==r["recon_sha256"],"frame recon identity")
        planes=[]
        for start,n in ((0,1920*1080),(1920*1080,1920*1080//4),(1920*1080*5//4,1920*1080//4)):
            e=sum((x-y)**2 for x,y in zip(u[start:start+n],v[start:start+n]))
            planes.append(dict(sse=e,psnr_db=10*math.log10(n*65025/e) if e else None))
        out.append(dict(index=i,bits=r["bits"],planes=planes))
    return out

def child(a,p):
    import adaptive_gpu,partition_motion_gpu
    from wide_persistent import run
    name,arm=a.arm.split("-");item=p["sources"][name];m=json.loads(Path(item["manifest"]).read_text());raw=raw_source(item,m)
    base=adaptive_gpu.AdaptiveGPU;samples=[]
    class Measured(base):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            try:samples.append(gpu_sample(cgroup()["path"],(1,1024**3)))
            except BaseException as exc:self.close(exc);raise
        def close(self,primary=None):
            if primary is None:
                try:samples.append(gpu_sample(cgroup()["path"],(1,1024**3)))
                except BaseException as exc:primary=exc
            return super().close(primary)
    kw={k:m[k] for k in FIELDS};assets=dict(m["assets"],cubin=p["cubin"])
    start=time.monotonic_ns()
    with patch.object(adaptive_gpu,"AdaptiveGPU",Measured),patch.object(partition_motion_gpu,"PartitionMotionGPU",ChildReuseMotionGPU):
        r=(run_candidate if arm=="B" else run)(io.BytesIO(raw),a.out,frames=2,assets=assets,context_info={"r7_b04_arm":a.arm,"formal_authority":False},expected_source_sha256=item["prefix_sha256"],decode_timeout=30,lane_cpu=0,**kw)
    elapsed=time.monotonic_ns()-start
    d=r["context"]["device"];need(r["dual_decoder_exact"] and d["context_destroyed"] and not d["cleanup_errors"],"codec teardown")
    need(samples and all(x["bytes"]<=1024**3 for x in samples),"GPU bound")
    gpu_idle()
    q=quality(raw,a.out/"selected.ivf",m,r["recon_sha256"],a.out/"frames.jsonl")
    stats=r["context"].get("r7_motion_portfolio")
    need((stats is not None)==(arm=="B"),"policy coverage")
    z=dict(arm=a.arm,wall_ns=elapsed,quality=q,policy=stats,wave=d["score_scheduler"],launches=d["launches"],device_bytes=d["device_plus_scratch"],gpu_samples=samples,ivf_sha256=r["ivf_sha256"],recon_sha256=r["recon_sha256"],ledger_sha256=r["ledger_sha256"],dual_decoder_exact=True,context_destroyed=True,formal_authority=False)
    with (a.out/"b04.json").open("x") as f:json.dump(z,f,sort_keys=True,allow_nan=False)
    print(json.dumps(z,sort_keys=True),flush=True)

def compare(a,b):
    need(len(a["quality"])==len(b["quality"])==2,"pair extent")
    delta=[]
    for x,y in zip(a["quality"],b["quality"]):
        need(x["index"]==y["index"],"frame pair")
        delta.append(dict(index=x["index"],bit_ratio=y["bits"]/x["bits"],psnr_delta_db=[v["psnr_db"]-u["psnr_db"] if u["psnr_db"] is not None and v["psnr_db"] is not None else None for u,v in zip(x["planes"],y["planes"])]))
    return dict(frames=delta,bits_ratio=sum(x["bits"] for x in b["quality"])/sum(x["bits"] for x in a["quality"]),historical_wall_ratio=a["wall_ns"]/b["wall_ns"],candidate_groups=b["wave"]["groups"],baseline_groups=a["wave"]["groups"],pruned=b["policy"]["policy"]["pruned"])

def parent(a,p):
    import importlib.util
    spec=importlib.util.spec_from_file_location("b04_witness",a.witness);w=importlib.util.module_from_spec(spec);spec.loader.exec_module(w)
    for item in p["sources"].values():
        m=json.loads(Path(item["manifest"]).read_text());need(digest_file(Path(m["source"]))==item["source_sha256"],"source full pin")
    for path,d in p["retained_files"].items():need(digest_file(Path(path))==d,"retained baseline pin")
    old=Path(p["retained_report"]);r=json.loads(old.read_text());item=p["sources"]["BBB"];m=json.loads(Path(item["manifest"]).read_text())
    retained=dict(quality=quality(raw_source(item,m),old.parent/"selected.ivf",m,r["recon_sha256"],old.parent/"frames.jsonl"),wall_ns=p["retained_wall_ns"],wave=r["context"]["device"]["score_scheduler"])
    a.out.mkdir(mode=0o700);db=sqlite3.connect(a.out/"attempts.sqlite",isolation_level=None);db.execute("PRAGMA synchronous=FULL")
    db.execute("CREATE TABLE attempts(ordinal INTEGER PRIMARY KEY,arm TEXT,status TEXT,receipt TEXT)")
    db.execute("CREATE TABLE plan(pin TEXT PRIMARY KEY)");db.execute("INSERT INTO plan VALUES(?)",(a.pin,))
    host=PanelHost(w,timeout=90,diagnostic_cpus=(0,));results={}
    with host.lease():
        free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True).strip())
        need(free>=2048,"GPU free margin")
        for i,arm in enumerate(p["order"]):
            host.admit(dict(arm=arm,scope="B04 matched content screening"))
            need(db.execute("SELECT ordinal,arm,status FROM attempts ORDER BY ordinal").fetchall()==[(j,x,"PASS") for j,x in enumerate(p["order"][:i])],"attempt budget")
            db.execute("INSERT INTO attempts VALUES(?,?,?,NULL)",(i,arm,"STARTED",None)[:3]);out=a.out/arm
            try:
                cmd=[sys.executable,"-B",str(Path(__file__).resolve()),"--plan",str(a.plan),"--pin",a.pin,"--witness",str(a.witness),"--out",str(out),"--arm",arm]
                with (a.out/(arm+".log")).open("x") as log:host.invoke(cmd,log)
                rec=json.loads((out/"b04.json").read_text())
                need(rec["dual_decoder_exact"] and rec["context_destroyed"],"receipt scope")
                db.execute("UPDATE attempts SET status='PASS',receipt=? WHERE ordinal=?",(digest_file(out/"b04.json"),i));results[arm]=rec
            except BaseException:
                db.execute("UPDATE attempts SET status='FAIL' WHERE ordinal=?",(i,));raise
        gpu_idle()
    db.close()
    summary=dict(status="B04_SCOPED_CONTENT",results=results,BBB=compare(retained,results["BBB-B"]),Bigora=compare(results["Bigora-A"],results["Bigora-B"]),formal_authority=False)
    with (a.out/"summary.json").open("x") as f:json.dump(summary,f,sort_keys=True,allow_nan=False)
    print(json.dumps(summary,sort_keys=True),flush=True)
def main():
    ap=argparse.ArgumentParser()
    for k in ("plan","witness","out"):ap.add_argument("--"+k,type=Path,required=True)
    ap.add_argument("--pin",required=True);ap.add_argument("--arm",choices=("BBB-B","Bigora-A","Bigora-B"));a=ap.parse_args()
    p=load(a)
    if a.arm:child(a,p)
    else:parent(a,p)
if __name__=="__main__":main()
