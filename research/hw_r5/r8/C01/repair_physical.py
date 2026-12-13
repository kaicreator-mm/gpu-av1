"""One owner-authorized repaired integrated physical witness; no baseline replay."""
import argparse,hashlib,io,json,os,sqlite3,subprocess,sys,time,threading
from pathlib import Path
from unittest.mock import patch
from schedule_portfolio import need
from stream_output import digest_file
from panel_host import PanelHost,load_witness,cgroup,gpu_idle,gpu_sample
from dc_prepare import module
from combined_resident import combined_scope

def pinned(ref):
    p=Path(ref["path"])
    need(p.is_absolute() and p.resolve()==p and digest_file(p)==ref["sha256"],"exact asset "+str(p))
    return p

def load(a):
    p=json.loads(pinned(dict(path=a.plan,sha256=a.pin)).read_text())
    need(p["schema"]=="r8.c01.repair-integrated.v1" and p["max_starts"]==1 and p["formal54"]==0
         and p["owner_comment"]=="7666893022","authorized scope")
    need(pinned(p["runner"])==Path(__file__).resolve(),"runner identity")
    m=json.loads(pinned(p["manifest"]).read_text());old=json.loads(pinned(p["legacy_plan"]).read_text())
    need(m["qindex"]==208 and old["frames"]==2 and old["source_sha256"]==m["source_sha256"],"retained strategy")
    for ref in [*m["assets"].values(),m["cost_pin"],m["entropy_pin"],old["cubin"],old["packed"],p["witness"],p["baseline"],*p["prior_ledgers"]]:pinned(ref)
    for ref in p["prior_ledgers"]:
        with sqlite3.connect(pinned(ref).as_uri()+"?mode=ro",uri=True) as db:
            need(db.execute("SELECT arm,status FROM attempts ORDER BY arm").fetchall()==[("A","PASS"),("B","FAIL")],"historical charges")
    module(p["extension"])
    return p,m,old

def check_source(p,m):
    tree=json.loads(pinned(p["tree"]).read_text());root=Path(p["source_root"])
    need(tree["sha"]==p["tree_sha"] and not tree["truncated"],"exact source tree")
    count=0
    for x in tree["tree"]:
        if x["type"]!="blob":continue
        f=root/x["path"];b=os.readlink(f).encode() if x["mode"]=="120000" else f.read_bytes()
        need(hashlib.sha1(("blob %d"%len(b)).encode()+b"\0"+b).hexdigest()==x["sha"],"source blob "+x["path"])
        count+=1
    need(count==p["blob_count"],"source extent")
    pinned(dict(path=str(root/"research/g06f/f01/cdf_tables.json"),sha256="306955897927e5e74da97be6d3da5126cda2e73ff96bea542e1aaad4fe6f0b70"))
    need(digest_file(Path(m["source"]))==m["source_sha256"],"source file")
    import adaptive_gpu,ac_wire,dc_prepare,resident_lookahead,combined_resident,candidate_scope
    for mod in (adaptive_gpu,ac_wire,dc_prepare,resident_lookahead,combined_resident,candidate_scope):
        need(Path(mod.__file__).resolve().is_relative_to(root),"source import provenance")
    need(adaptive_gpu.acwire is ac_wire,"validation binding")

def child(a,p,m,old):
    root=Path(p["output"])
    need(a.parent==os.getppid() and a.parent>1,"admitted parent")
    with sqlite3.connect((root/"attempts.sqlite").as_uri()+"?mode=ro",uri=True) as db:
        need(db.execute("SELECT status FROM attempts").fetchall()==[("STARTED",)],"durable reservation")
    from wide_persistent import run
    import adaptive_gpu
    from r7_child_motion import ChildReuseMotionGPU
    with open(m["source"],"rb") as f:raw=f.read(2*1920*1080*3//2)
    need(hashlib.sha256(raw).hexdigest()==old["prefix_sha256"],"source prefix")
    samples=[];base=adaptive_gpu.AdaptiveGPU
    class Measured(base):
        def __init__(self,*args,**kwargs):
            super().__init__(*args,**kwargs)
            try:
                need(isinstance(self.partition_motion_gpu,ChildReuseMotionGPU),"motion provider identity")
                samples.append(gpu_sample(cgroup()["path"],(1,1024**3)))
            except BaseException as e:self.close(e);raise
        def close(self,primary=None):
            if primary is None:
                try:samples.append(gpu_sample(cgroup()["path"],(1,1024**3)))
                except BaseException as e:primary=e
            return super().close(primary)
    fields=("qindex","batch_score","entropy_pin","cost_pin","resident_score","shared_source","compact_prediction","byte_pixels","cpu_projection","motion_trials","anchor_reuse","leaf_reuse","leaf_metadata","stream_ordered_io")
    kw={k:m[k] for k in fields};assets=dict(m["assets"],cubin=old["cubin"])
    t=time.monotonic_ns()
    with patch.object(adaptive_gpu,"AdaptiveGPU",Measured),combined_scope(packed_pin=old["packed"],threshold_pin=p["extension"],variant="avx2"):
        r=run(io.BytesIO(raw),root/"C",frames=2,assets=assets,context_info={"r8_repair_integrated":True,"formal_authority":False},expected_source_sha256=old["prefix_sha256"],decode_timeout=30,lane_cpu=0,**kw)
    elapsed=time.monotonic_ns()-t
    d=r["context"]["device"];w=d["score_scheduler"];q=r["context"];l=q["r8_resident_lookahead"];dc=q["r8_dc_prepare"]
    base=json.loads(pinned(p["baseline"]).read_text())
    need(r["dual_decoder_exact"] and d["context_destroyed"] and not d["cleanup_errors"],"actual decode/cleanup")
    need(all(r[k]==base[k] for k in ("ivf_sha256","recon_sha256","ledger_sha256")),"exact retained output")
    need(w["waves"]==w["collected"]==w["enqueued"]==d["frontier_batches"]==q["ordered_io"]["queued_downloads"]
         and w["groups"]==base["wave"]["groups"] and w["candidates"]==base["wave"]["candidates"] and w["waves"]<base["wave"]["waves"],"actual aggregate work")
    need(dc["pairs"]==l["lookahead"]["prepared"]==l["lookahead"]["prepared_consumed"]>0
         and dc["variant"]=="avx2" and l["avoided_submissions"]==base["wave"]["waves"]-w["waves"],"actual preparation retirement")
    need(samples and all(x["bytes"]<=1024**3 for x in samples),"GPU sample bound")
    info=dict(status="ACTUAL_REPAIRED_INTEGRATED",wall_ns=elapsed,frames=2,wave=w,lookahead=l,dc=dc,device=d,
              ordered_io=q["ordered_io"],native_anchor=q["native_anchor"],native_cost=q["native_cost"],
              gpu_samples=samples,dual_decoder_exact=True,context_destroyed=True,formal_authority=False,
              **{k:r[k] for k in ("ivf_sha256","recon_sha256","ledger_sha256")})
    gpu_idle()
    with (root/"C"/"repair.json").open("x") as f:json.dump(info,f,sort_keys=True,allow_nan=False)
    print(json.dumps(dict(wall_ns=elapsed,waves=w["waves"],groups=w["groups"],candidates=w["candidates"],dc=dc,
                          avoided=l["avoided_submissions"],prepare_ns=l["lookahead"]["prepare_ns"]),sort_keys=True),flush=True)

def parent(a,p,m,old):
    check_source(p,m)
    if a.check:
        print("PRECHECK_PASS exact source, retained charges, native extension and runtime pins; no CUDA",flush=True);return
    root=Path(p["output"]);need(not root.exists(),"one new witness only")
    host=PanelHost(load_witness(p["witness"]["path"]),timeout=90,diagnostic_cpus=(0,))
    with host.lease():
        free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True).strip())
        need(free>=2048,"live headroom")
        root.mkdir(mode=0o700)
        with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
            db.execute("PRAGMA synchronous=FULL");db.execute("CREATE TABLE authority(pin TEXT PRIMARY KEY)");db.execute("INSERT INTO authority VALUES(?)",(a.pin,))
            db.execute("CREATE TABLE attempts(arm TEXT PRIMARY KEY,status TEXT,receipt TEXT)")
            host.admit(dict(arm="C",scope="R8_C01_OWNER_REPAIRED_INTEGRATED_BBB2"))
            db.execute("INSERT INTO attempts VALUES('C','STARTED',NULL)")
            try:
                cmd=[sys.executable,"-B",str(Path(__file__).resolve()),"--plan",a.plan,"--pin",a.pin,"--parent",str(os.getpid())]
                t=time.monotonic_ns();samples=[];stop=threading.Event()
                def sample():
                    while not stop.wait(0.75):
                        try:
                            x=subprocess.check_output(["nvidia-smi","--query-gpu=utilization.gpu,memory.used","--format=csv,noheader,nounits"],text=True,timeout=3)
                            u,mem=map(int,x.strip().split(","));samples.append(dict(ns=time.monotonic_ns(),gpu_percent=u,memory_mib=mem))
                        except Exception:break
                monitor=threading.Thread(target=sample,daemon=True);monitor.start()
                try:
                    with (root/"C.log").open("x") as log:host.invoke(cmd,log)
                finally:
                    stop.set();monitor.join()
                    with (root/"utilization-samples.json").open("x") as f:json.dump(samples,f,sort_keys=True)
                service=time.monotonic_ns()-t
                rec=root/"C"/"repair.json";res=json.loads((root/"C.resource.json").read_text())
                need(res["status"]=="SCOPED_RESOURCE_PASS" and res["after"]["swap_current"]==0 and res["window"]["swap_out_pages"]==0,"resource retirement")
                r=json.loads(rec.read_text());gpu_idle()
                report=dict(status="PASS_SCOPED_REPAIRED_INTEGRATION",service_ns=service,wall_ns=r["wall_ns"],frames=2,
                    waves=r["wave"]["waves"],groups=r["wave"]["groups"],candidates=r["wave"]["candidates"],dc=r["dc"],
                    avoided=r["lookahead"]["avoided_submissions"],prepare_ns=r["lookahead"]["lookahead"]["prepare_ns"],
                    samples=samples,receipt_sha256=digest_file(rec),resource_sha256=digest_file(root/"C.resource.json"),
                    formal_authority=False,default_promotion=False,comparison="historical exact output; not contemporaneous matched timing")
                with (root/"report.json").open("x") as f:json.dump(report,f,sort_keys=True)
                db.execute("UPDATE attempts SET status='PASS',receipt=?",(report["receipt_sha256"],))
                print(json.dumps(report,sort_keys=True),flush=True)
            except BaseException:
                db.execute("UPDATE attempts SET status='FAIL'");raise

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--plan",required=True);ap.add_argument("--pin",required=True)
    ap.add_argument("--check",action="store_true");ap.add_argument("--parent",type=int)
    a=ap.parse_args();p,m,old=load(a)
    if a.parent is None:parent(a,p,m,old)
    else:child(a,p,m,old)
