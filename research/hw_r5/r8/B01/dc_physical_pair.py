"""One bounded paired actual encode, reusing the R7 C01 physical child and PanelHost.
Only the DC preparation callback differs. The historical plan is data, not
dispatch authority. This R8 JIT owns exactly two starts, no retry or formal use.
"""
import argparse,hashlib,json,os,sqlite3,subprocess,sys,time
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from schedule_portfolio import need
from stream_output import digest_file
from panel_host import PanelHost,load_witness,cgroup,gpu_idle
from dc_prepare import candidate_scope, module
from contextlib import contextmanager
from unittest.mock import patch
from time import perf_counter_ns

@contextmanager
def candidate(pin,enabled):
    import deferred_anchor_cost as dc
    base=dc.DeferredAnchorCost
    class Measured(base):
        def __init__(self,encoder,device,**kw):
            self.lookup=None
            with candidate_scope(encoder,device.native,pin,'avx2') if enabled else nullcontext() as lookup:
                super().__init__(encoder,device,**kw)
                self.lookup=lookup
            original=self.prepare;self.prep_calls=0;self.prep_ns=0
            def timed(owner,src,pred,*args,**kwargs):
                if type(pred) is int:return original(owner,src,pred,*args,**kwargs)
                t=perf_counter_ns()
                try:return original(owner,src,pred,*args,**kwargs)
                finally:self.prep_calls+=1;self.prep_ns+=perf_counter_ns()-t
            self.prepare=timed
        def report(self):
            r=super().report();stats=self.lookup.finish() if self.lookup is not None else None
            need(self.prep_calls>0 and (stats is None or stats['pairs']==self.prep_calls),'DC preparation retirement')
            r['r8_b01_preparation']=dict(calls=self.prep_calls,ns=self.prep_ns,variant='avx2' if enabled else 'baseline',lookup=stats)
            return r
    with patch.object(dc,'DeferredAnchorCost',Measured):yield
import resident_anchor_candidate as legacy

def pin(p,h):
    p=Path(p);need(p.is_absolute() and p.resolve()==p and digest_file(p)==h,"exact asset identity")
    return p

def load(a):
    p=json.loads(pin(a.plan,a.pin).read_text())
    need(p["schema"]=="r8.b01.dc-pair.v1" and p["max_starts"]==2 and p["formal54"]==0
         and p["status"]=="CONTROLLER_DIAGNOSTIC_ADMITTED" and p["arms"]==["A","B"],"prospective pair scope")
    need(p["r00"]=="b49168f79ae76ca42cf4c2bb36571f2806183917" and p["source"]=="f771613eb365b5540be531604f158f1fa3703277","integrated source identity")
    for ref in p["files"].values():pin(ref["path"],ref["sha256"])
    need(Path(p["files"]["runner"]["path"])==Path(__file__).resolve(),"runner identity")
    m=json.loads(pin(p["manifest"]["path"],p["manifest"]["sha256"]).read_text())
    inherited=json.loads(pin(p["legacy_plan"]["path"],p["legacy_plan"]["sha256"]).read_text())
    need(inherited["frames"]==2 and inherited["source_sha256"]==m["source_sha256"] and m["qindex"]==208,"same retained scope")
    for ref in [*m["assets"].values(),m["cost_pin"],m["entropy_pin"],inherited["cubin"],inherited["packed"],p["witness"]]:pin(ref["path"],ref["sha256"])
    module(p["files"]["extension"])
    return p,m,inherited

def source_check(p,m):
    inv=json.loads(pin(p["source_tree"]["path"],p["source_tree"]["sha256"]).read_text())
    root=Path(p["source_root"]);need(inv["sha"]=="73f9ada761121a1af12864d9696806e8739897a3" and not inv["truncated"],"source tree")
    count=0
    for x in inv["tree"]:
        if x["type"]!="blob":continue
        f=root/x["path"];raw=os.readlink(f).encode() if x["mode"]=="120000" else f.read_bytes()
        need(hashlib.sha1(("blob %d"%len(raw)).encode()+b"\0"+raw).hexdigest()==x["sha"],"source blob "+x["path"])
        count+=1
    need(count==3689,"source extent")
    pin(str(root/"research/g06f/f01/cdf_tables.json"),"306955897927e5e74da97be6d3da5126cda2e73ff96bea542e1aaad4fe6f0b70")
    need(digest_file(Path(m["source"]))==m["source_sha256"],"source file identity")
    # Verify loaded modules actually come from the integrated mirror.
    import ac_wire,adaptive_gpu,motion_frontier,candidate_scope,panel_host
    for mod in (ac_wire,adaptive_gpu,motion_frontier,candidate_scope,panel_host,legacy):
        need(Path(mod.__file__).resolve().is_relative_to(root),"source import provenance")
    need(adaptive_gpu.acwire is ac_wire,"actual validation binding")

def child(a,p,m,old):
    need(a.parent==os.getppid() and a.parent>1,"admitted parent only")
    root=Path(p["output"])
    with sqlite3.connect((root/"attempts.sqlite").as_uri()+"?mode=ro",uri=True) as db:
        need(db.execute("SELECT status FROM attempts WHERE arm=?",(a.arm,)).fetchone()==("STARTED",),"durable reservation")
    with candidate(p["files"]["extension"],a.arm=="B"):
        legacy.child(SimpleNamespace(out=root/a.arm),old,m)

def parent(a,p,m,old):
    source_check(p,m)
    if a.check:
        print("PRECHECK_PASS: exact integrated source, generated CDF, runtime pins and native DC preparation; no GPU work",flush=True);return
    root=Path(p["output"]);need(not root.exists(),"exclusive pair output")
    host=PanelHost(load_witness(p["witness"]["path"]),timeout=90,diagnostic_cpus=(0,))
    with host.lease():
        free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True).strip())
        need(free>=2048,"live GPU headroom")
        root.mkdir(mode=0o700)
        with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
            db.execute("PRAGMA synchronous=FULL");db.execute("CREATE TABLE authority(pin TEXT PRIMARY KEY)");db.execute("INSERT INTO authority VALUES(?)",(a.pin,))
            db.execute("CREATE TABLE attempts(arm TEXT PRIMARY KEY,status TEXT,receipt TEXT)")
            rows=[]
            for arm in p["arms"]:
                gpu_idle()
                host.admit(dict(arm=arm,scope="R8_B01_BBB2_Q208_DC_PREPARATION"))
                db.execute("INSERT INTO attempts VALUES(?,'STARTED',NULL)",(arm,))
                try:
                    cmd=[sys.executable,"-B",str(Path(__file__).resolve()),"--plan",a.plan,"--pin",a.pin,"--arm",arm,"--parent",str(os.getpid())]
                    start=time.monotonic_ns()
                    with (root/(arm+".log")).open("x") as log:host.invoke(cmd,log)
                    service=time.monotonic_ns()-start
                    rec=root/arm/"c01.json";r=json.loads(rec.read_text());res=json.loads((root/(arm+".resource.json")).read_text())
                    need(res["status"]=="SCOPED_RESOURCE_PASS" and res["after"]["swap_current"]==0 and res["window"]["swap_out_pages"]==0 and r["dual_decoder_exact"] and r["context_destroyed"],"resource and codec gate")
                    prep=r["cost"]["r8_b01_preparation"];need(prep["variant"]==("avx2" if arm=="B" else "baseline") and prep["calls"]==21261 and prep["ns"]>0,"actual DC preparation")
                    row=dict(arm=arm,prepare_calls=prep["calls"],prepare_ns=prep["ns"],service_ns=service,wall_ns=r["wall_ns"],plan_ns=r["wave"]["plan_ns"],enqueue_ns=r["wave"]["enqueue_ns"],collect_ns=r["wave"]["collect_ns"],waves=r["wave"]["waves"],groups=r["wave"]["groups"],candidates=r["wave"]["candidates"],ivf_sha256=r["ivf_sha256"],recon_sha256=r["recon_sha256"],ledger_sha256=r["ledger_sha256"],resource_sha256=digest_file(root/(arm+".resource.json")),receipt_sha256=digest_file(rec))
                    if rows:
                        need(all(row[k]==rows[0][k] for k in ("prepare_calls","waves","groups","candidates","ivf_sha256","recon_sha256","ledger_sha256")),"same-work output drift")
                    rows.append(row)
                    db.execute("UPDATE attempts SET status='PASS',receipt=? WHERE arm=?",(row["receipt_sha256"],arm))
                    print(json.dumps(row,sort_keys=True),flush=True)
                except BaseException:
                    db.execute("UPDATE attempts SET status='FAIL' WHERE arm=?",(arm,));raise
            gpu_idle()
        report=dict(status="SCOPED_PAIRED_DIAGNOSTIC",arms=rows,prepare_speedup=rows[0]["prepare_ns"]/rows[1]["prepare_ns"],wall_speedup=rows[0]["wall_ns"]/rows[1]["wall_ns"],service_speedup=rows[0]["service_ns"]/rows[1]["service_ns"],formal_authority=False,default_promotion=False,scope="one short paired same-work observation; no long throughput or GPU occupancy qualification")
        with (root/"pair.json").open("x") as f:json.dump(report,f,sort_keys=True,allow_nan=False)
        print(json.dumps(report,sort_keys=True),flush=True)

def main():
    ap=argparse.ArgumentParser();ap.add_argument("--plan",required=True);ap.add_argument("--pin",required=True);ap.add_argument("--arm",choices=("A","B"));ap.add_argument("--parent",type=int);ap.add_argument("--check",action="store_true")
    a=ap.parse_args();p,m,old=load(a)
    if a.parent is None:need(a.arm is None,"parent scope");parent(a,p,m,old)
    else:need(not a.check and a.arm is not None,"child scope");child(a,p,m,old)
if __name__=="__main__":main()
