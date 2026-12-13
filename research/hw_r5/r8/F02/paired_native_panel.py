"""F02 two-source same-GOP native diagnostic, one pair per source.
External controller must bind current scope/budget before execute.
Does NOT satisfy transferred full-motion/two-vs-three capacity obligations.
"""
import json,sqlite3,sys,threading,time
from pathlib import Path
from unittest.mock import patch
import panel_host
from panel_host import PanelHost,load_witness,cgroup,check_limits,gpu_idle,gpu_sample,child
from native_gop_quality import pin,sha,measure,BYTES
from ordered_progress import OrderedProgress
from pareto import choose,compare,need
HEAD="12ad8d2af01105be3a294a15a82e049859473672"
N=360
POLICIES=("cpu-declared","gpu-wide")
MODES={"cpu-declared":"encode-declared-gop-refill-stream","gpu-wide":"encode-numeric-gop-wide-stream"}
def load(path,digest):
    p=json.loads(pin(dict(path=str(Path(path).resolve()),sha256=digest)).read_text())
    need(p["schema"]=="r8.f02.paired-native.v1" and p["source_head"]==HEAD and p["frames"]==N and p["gop"]==40 and p["lanes"]==3,"scope")
    need(tuple(p["policies"])==POLICIES and p["max_pairs"]==2 and p["max_starts"]==4 and p["formal54"]==0 and p["capacity_charged"]==3,"budget scope")
    need(pin(p["runner"])==Path(__file__).resolve(),"runner")
    for k,module in (("observer","ordered_progress.py"),("quality","native_gop_quality.py")):
        need(pin(p[k])==Path(__file__).resolve().with_name(module),k)
    assets={k:pin(p[k]) for k in ("binary","algorithm","cubin","witness")}
    need(set(p["sources"])=={"BBB","Bigora"},"source coverage")
    for name,ref in p["sources"].items():
        a=pin(ref);need(a.stat().st_size==N*BYTES,"source extent");assets[name]=a
    need(p["sources"]["BBB"]["sha256"]!=p["sources"]["Bigora"]["sha256"],"distinct source")
    return p,assets
def run(path,digest,mode):
    p,a=load(path,digest)
    if mode=="--check":
        print("PREFLIGHT PASS: 360-frame BBB/Bigora, 2 policies, 2 pairs, 4 starts, no dispatch");return
    need(mode=="--execute" and p.get("qualification_authority") is not None,"controller admission required")
    auth=json.loads(pin(p["qualification_authority"]).read_text())
    need(auth["task"]=="R8-F02" and auth["source_head"]==HEAD and auth["E01_E02_accepted"] is True and auth["max_pairs"]==2 and auth["max_starts"]==4 and auth["capacity_charged"]==3 and auth["formal54"]==0,"admission binding")
    root=Path(p["output"]);need(not root.exists(),"no replay")
    check_limits(cgroup(),cpus=(0,1,2));root.mkdir(mode=0o700)
    host=PanelHost(load_witness(a["witness"]),timeout=300,diagnostic_cpus=(0,1,2))
    pairs=[];results={}
    with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("CREATE TABLE attempts(source TEXT,policy TEXT,status TEXT,PRIMARY KEY(source,policy))")
        for name,order in (("BBB",POLICIES),("Bigora",POLICIES[::-1])):
            rows={};results[name]=rows
            for policy in order:
                d=root/name/policy;d.mkdir(parents=True)
                obs=OrderedProgress(d/"encode");samples=[];errors=[];stop=threading.Event();abort=threading.Event();timing=[]
                def monitor():
                    i=0
                    while not stop.wait(.1):
                        try:
                            obs.read();i+=1
                            if policy=="gpu-wide" and i%5==0:samples.append(gpu_sample(cgroup()["path"],(1,1<<30)))
                        except BaseException as e:errors.append(str(e));abort.set();return
                def timed_child(cmd,log,timeout,cancel=None):
                    t=time.monotonic_ns()
                    try:return child(cmd,log,timeout,abort)
                    finally:timing.append(time.monotonic_ns()-t)
                with host.lease():
                    host.admit(dict(scope="R8_F02_TWO_SOURCE_NATIVE",source=name,policy=policy))
                    db.execute("INSERT INTO attempts VALUES(?,?,'STARTED')",(name,policy))
                    try:
                        cmd=[str(a["binary"]),MODES[policy],str(a["algorithm"]),str(a[name]),str(d/"encode"),str(N),"1920","1080","3","40"]
                        if policy=="gpu-wide":cmd.append(str(a["cubin"]))
                        t=time.monotonic_ns();worker=threading.Thread(target=monitor,daemon=True);worker.start()
                        try:
                            with patch.object(panel_host,"child",timed_child):
                                with (d/"encode.log").open("x") as log:host.invoke(cmd,log)
                        finally:stop.set();worker.join()
                        obs.read();elapsed=time.monotonic_ns()-t
                        need(not errors and len(timing)==1,"monitor completion");gpu_idle()
                        resource=json.loads((d/"encode.resource.json").read_text())
                        need(resource["status"]=="SCOPED_RESOURCE_PASS" and resource["window"]["swap_out_pages"]==0 and resource["after"]["swap_current"]==0,"resource completion")
                        if policy=="gpu-wide":
                            need(any(x["processes"] for x in samples),"physical GPU observation")
                            m=json.loads((d/"encode/continuous-numeric-metrics.json").read_text())
                            need(m["frames_retired"]==360 and m["sessions"]==9 and m["physical_closes"]==9 and m["frame_advances"]==351 and m["pool_uploads"]==360 and m["numeric_group_sb"]==8 and m["direct_pinned_publication"],"native work")
                        else:m=None
                        with (d/"progress.json").open("x") as f:json.dump(dict(samples=obs.samples,summary=obs.summary(),gpu_samples=samples,errors=errors),f,sort_keys=True)
                    except BaseException:
                        db.execute("UPDATE attempts SET status='FAIL' WHERE source=? AND policy=?",(name,policy));raise
                # Release GPU before post-run decoding/quality work.
                try:
                    q=measure(a[name],d/"encode",40,elapsed/1e9,policy,d,frames=N)
                    row=dict(q,schema="r7.measurement.v1",source_sha256=p["sources"][name]["sha256"],source_receipt_sha256=sha(d/"encode.resource.json"),encode_fps=N*1e9/timing[0],steady=obs.summary(),metrics=m,formal_authority=False)
                    need(row["encode_fps"]>=row["service_fps"],"timing")
                    with (d/"report.json").open("x") as f:json.dump(row,f,sort_keys=True,allow_nan=False)
                    rows[policy]=row;db.execute("UPDATE attempts SET status='PASS' WHERE source=? AND policy=?",(name,policy))
                except BaseException:
                    db.execute("UPDATE attempts SET status='FAIL' WHERE source=? AND policy=?",(name,policy));raise
            b,c=(rows[k] for k in POLICIES)
            pairs.append(compare(b,c,a_tail=b["frame_y_psnr"],b_tail=c["frame_y_psnr"],steady_a=b["steady"]["steady_fps"],steady_b=c["steady"]["steady_fps"]))
        need(db.execute("SELECT count(*) FROM attempts WHERE status='PASS'").fetchone()==(4,),"all paired rows")
    report=choose(baseline=POLICIES[0],policies=POLICIES,sources=tuple(p["sources"][k]["sha256"] for k in ("BBB","Bigora")),comparisons={POLICIES[1]:pairs})
    report.update(scope="native fixed GLOBALMV GOP40 only",capacity_transfer_open=True,full_f02_qualified=False,formal_authority=False)
    with (root/"report.json").open("x") as f:json.dump(report,f,sort_keys=True,allow_nan=False)
if __name__=="__main__":run(*sys.argv[1:])
