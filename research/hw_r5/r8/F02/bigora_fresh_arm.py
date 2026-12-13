"""Prospective targeted Bigora repair: one fresh service per arm.
Never run without a newly admitted repair plan; original attempts immutable.
"""
import hashlib,json,sqlite3,sys,threading,time
from pathlib import Path
from unittest.mock import patch
import panel_host
from panel_host import PanelHost,load_witness,cgroup,check_limits,gpu_idle,gpu_sample,child
from native_gop_quality import pin,sha,measure,BYTES
from ordered_progress import OrderedProgress
from pareto import compare,need
HEAD="12ad8d2af01105be3a294a15a82e049859473672"
MODES={"gpu-wide":"encode-numeric-gop-wide-stream","cpu-declared":"encode-declared-gop-refill-stream"}
def load(path,digest):
    p=json.loads(pin(dict(path=str(Path(path).resolve()),sha256=digest)).read_text())
    need(p["schema"]=="r8.f02.bigora-repair.v1" and p["source_head"]==HEAD and p["frames"]==360 and p["gop"]==40 and p["lanes"]==3,"scope")
    need(p["prior_reserved_pairs"]==2 and p["repair_pairs"]==1 and p["max_starts"]==2 and p["formal54"]==0 and p["capacity_charged"]==3,"budget")
    need(pin(p["runner"])==Path(__file__).resolve(),"runner")
    for k,module in (("observer","ordered_progress.py"),("quality","native_gop_quality.py")):
        need(pin(p[k])==Path(__file__).resolve().with_name(module),k)
    old=pin(p["prior_ledger"])
    with sqlite3.connect(old.as_uri()+"?mode=ro&immutable=1",uri=True) as db:
        need(db.execute("SELECT source,policy,status FROM attempts ORDER BY source,policy").fetchall()==[("BBB","cpu-declared","PASS"),("BBB","gpu-wide","PASS"),("Bigora","gpu-wide","FAIL")],"retained original ledger")
    a={k:pin(p[k]) for k in ("binary","algorithm","source","cubin","witness")}
    need(a["source"].stat().st_size==360*BYTES,"source extent")
    return p,a
def run(path,digest,mode):
    p,a=load(path,digest)
    if mode=="--check":
        print("PREFLIGHT PASS: original three charged starts immutable; one proposed repair pair; no dispatch");return
    need(mode in MODES and p.get("qualification_authority") is not None,"new prospective repair admission required")
    auth=json.loads(pin(p["qualification_authority"]).read_text())
    need(auth["source_head"]==HEAD and auth["task"]=="R8-F02" and auth["repair_pairs"]==1 and auth["max_starts"]==2 and auth["formal54"]==0 and auth["capacity_charged"]==3 and auth["prior_reserved_pairs"]==2,"repair authority")
    cg=cgroup();check_limits(cg,cpus=(0,1,2));need(cg["memory_max"]==12*(1<<30),"unchanged memory cap")
    root=Path(p["output"]);root.mkdir(mode=0o700,exist_ok=True)
    d=root/mode
    host=PanelHost(load_witness(a["witness"]),timeout=300,diagnostic_cpus=(0,1,2))
    with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("CREATE TABLE IF NOT EXISTS attempts(policy TEXT PRIMARY KEY,cgroup TEXT UNIQUE,status TEXT)")
        with host.lease():
            host.admit(dict(scope="R8_F02_BIGORA_TARGETED_REPAIR",policy=mode))
            db.execute("BEGIN IMMEDIATE")
            try:
                rows=db.execute("SELECT policy,cgroup,status FROM attempts").fetchall()
                need(rows==[] if mode=="gpu-wide" else len(rows)==1 and rows[0][0]=="gpu-wide" and rows[0][2]=="PASS" and rows[0][1]!=cg["path"],"fresh distinct cgroup and preceding successful arm")
                need(not d.exists(),"no replay")
                d.mkdir(mode=0o700)
                db.execute("INSERT INTO attempts VALUES(?,?,'STARTED')",(mode,cg["path"]))
                db.execute("COMMIT")
            except BaseException:db.execute("ROLLBACK");raise
            obs=OrderedProgress(d/"encode");samples=[];errors=[];stop=threading.Event();abort=threading.Event();timing=[]
            base=Path("/sys/fs/cgroup")/cg["path"].lstrip("/")
            def monitor():
                i=0
                while not stop.wait(.1):
                    try:
                        obs.read();i+=1
                        stat=dict(line.split() for line in (base/"memory.stat").read_text().splitlines())
                        z=dict(ns=time.monotonic_ns(),current=int((base/"memory.current").read_text()),anon=int(stat["anon"]),file=int(stat["file"]))
                        if mode=="gpu-wide" and i%5==0:z["gpu"]=gpu_sample(cg["path"],(1,1<<30))
                        samples.append(z)
                    except BaseException as e:errors.append(str(e));abort.set();return
            def timed(cmd,log,timeout,cancel=None):
                t=time.monotonic_ns()
                try:return child(cmd,log,timeout,abort)
                finally:timing.append(time.monotonic_ns()-t)
            try:
                cmd=[str(a["binary"]),MODES[mode],str(a["algorithm"]),str(a["source"]),str(d/"encode"),"360","1920","1080","3","40"]
                if mode=="gpu-wide":cmd.append(str(a["cubin"]))
                t=time.monotonic_ns();worker=threading.Thread(target=monitor,daemon=True);worker.start()
                try:
                    with patch.object(panel_host,"child",timed):
                        with (d/"encode.log").open("x") as log:host.invoke(cmd,log)
                finally:
                    stop.set();worker.join()
                    with (d/"memory-progress.json").open("x") as f:json.dump(dict(samples=samples,errors=errors,ordered=obs.samples),f,sort_keys=True)
                obs.read();elapsed=time.monotonic_ns()-t;gpu_idle()
                r=json.loads((d/"encode.resource.json").read_text())
                need(not errors and len(timing)==1 and r["status"]=="SCOPED_RESOURCE_PASS" and r["window"]["swap_out_pages"]==0 and r["after"]["swap_current"]==0,"resource completion")
                if mode=="gpu-wide":
                    need(any(z.get("gpu",{}).get("processes") for z in samples),"physical GPU observation")
                    m=json.loads((d/"encode/continuous-numeric-metrics.json").read_text())
                    need(m["frames_retired"]==360 and m["sessions"]==9 and m["physical_closes"]==9 and m["frame_advances"]==351 and m["pool_uploads"]==360 and m["direct_pinned_publication"],"native work")
                else:m=None
            except BaseException:
                db.execute("UPDATE attempts SET status='FAIL' WHERE policy=?",(mode,));raise
        try:
            q=measure(a["source"],d/"encode",40,elapsed/1e9,mode,d,frames=360)
            row=dict(q,schema="r7.measurement.v1",source_sha256=p["source"]["sha256"],source_receipt_sha256=sha(d/"encode.resource.json"),encode_fps=360e9/timing[0],steady=obs.summary(),metrics=m,formal_authority=False)
            need(row["encode_fps"]>=row["service_fps"],"timing")
            with (d/"report.json").open("x") as f:json.dump(row,f,sort_keys=True,allow_nan=False)
            db.execute("UPDATE attempts SET status='PASS' WHERE policy=?",(mode,))
        except BaseException:
            db.execute("UPDATE attempts SET status='FAIL' WHERE policy=?",(mode,));raise
    if mode=="cpu-declared":
        b,c=(json.loads((root/k/"report.json").read_text()) for k in ("cpu-declared","gpu-wide"))
        r=compare(b,c,a_tail=b["frame_y_psnr"],b_tail=c["frame_y_psnr"],steady_a=b["steady"]["steady_fps"],steady_b=c["steady"]["steady_fps"])
        with (root/"comparison.json").open("x") as f:json.dump(dict(r,full_f02_qualified=False,capacity_transfer_open=True),f,sort_keys=True)
if __name__=="__main__":run(*sys.argv[1:])
