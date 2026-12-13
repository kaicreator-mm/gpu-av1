"""Native shared-context capacity diagnostic: same 240 frames, 2/3 lanes.
Not the inherited rolling-motion capacity panel. Reuse PanelHost lease and
resource witness, preserve raw receipts and samples on failures.
"""
import argparse,json,os,sqlite3,subprocess,time,threading
from pathlib import Path
from schedule_portfolio import need
from stream_output import digest_file
from panel_host import PanelHost,load_witness,cgroup,check_limits,gpu_idle,gpu_sample,child
from unittest.mock import patch
import panel_host

def pin(x):
    p=Path(x["path"]);need(p.is_absolute() and p.resolve()==p and digest_file(p)==x["sha256"],"asset "+str(p));return p

def run(a):
    p=json.loads(pin(dict(path=a.plan,sha256=a.pin)).read_text())
    need(p["schema"]=="r8.e01.native-capacity.v1" and p["frames"]==240 and p["lanes"]==[2,3] and p["max_starts"]==2 and not p["formal54"],"scope")
    need(pin(p["runner"])==Path(__file__).resolve(),"runner")
    exe,alg,src,cubin,witness=[pin(p[k]) for k in ("binary","algorithm","source","cubin","witness")]
    n=a.lanes;cpus=tuple(range(n));check_limits(cgroup(),cpus=cpus)
    need(src.stat().st_size==240*1920*1080*3//2,"source extent")
    root=Path(p["output"]);root.mkdir(mode=0o700,exist_ok=True)
    out=root/str(n);need(not out.exists(),"no replay")
    args=[str(alg),str(src),str(out/"encode"),"240","1920","1080",str(n),str(cubin)]
    # Preflight before any reservation. Parent must exist for disk check.
    out.mkdir(mode=0o700)
    subprocess.run([str(exe),"resident-preflight",*args],check=True,timeout=15)
    with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("CREATE TABLE IF NOT EXISTS authority(pin TEXT PRIMARY KEY)")
        db.execute("INSERT OR IGNORE INTO authority VALUES(?)",(a.pin,))
        need(db.execute("SELECT pin FROM authority").fetchall()==[(a.pin,)],"ledger identity")
        db.execute("CREATE TABLE IF NOT EXISTS attempts(lanes INTEGER PRIMARY KEY,status TEXT)")
        need(db.execute("SELECT lanes,status FROM attempts ORDER BY lanes").fetchall()==([] if n==2 else [(2,"PASS")]),"capacity sequence")
        host=PanelHost(load_witness(witness),timeout=150,diagnostic_cpus=cpus)
        samples=[];errors=[];stop=threading.Event();abort=threading.Event()
        with host.lease():
            free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True,timeout=5).strip())
            need(free>=2048,"live headroom")
            host.admit(dict(scope="R8_NATIVE_BBB240_GOP2",lanes=n))
            db.execute("INSERT INTO attempts VALUES(?,'STARTED')",(n,))
            def monitor():
                while not stop.wait(.5):
                    try:
                        q=gpu_sample(cgroup()["path"],(1,1<<30))
                        u=subprocess.check_output(["nvidia-smi","--query-gpu=utilization.gpu,memory.used","--format=csv,noheader,nounits"],text=True,timeout=3)
                        util,mem=map(int,u.strip().split(","));samples.append(dict(**q,gpu_percent=util,memory_mib=mem))
                    except BaseException as e:errors.append(str(e));abort.set();return
            thread=threading.Thread(target=monitor,daemon=True)
            try:
                t=time.monotonic_ns();thread.start()
                try:
                    # Reuse existing child cancellation path for shared single PID.
                    with patch.object(panel_host,"child",lambda cmd,log,timeout,cancel=None:child(cmd,log,timeout,abort)):
                        with (out/"encode.log").open("x") as log:host.invoke([str(exe),"encode-resident-ip-stream",*args],log)
                finally:
                    stop.set();thread.join()
                    with (out/"gpu-samples.json").open("x") as f:json.dump(dict(samples=samples,errors=errors),f,sort_keys=True)
                elapsed=time.monotonic_ns()-t;gpu_idle()
                res=json.loads((out/"encode.resource.json").read_text())
                active=[q for q in samples if q["processes"]]
                need(active and not errors and res["status"]=="SCOPED_RESOURCE_PASS" and res["window"]["swap_out_pages"]==0 and res["after"]["swap_current"]==0,"resource completion")
            except BaseException:
                db.execute("UPDATE attempts SET status='FAIL' WHERE lanes=?",(n,));raise
        try:
            # Decode only after GPU release.
            folder=out/"encode";ivf=folder/"encoded.ivf";yuv=folder/"recon.yuv"
            need(yuv.stat().st_size==src.stat().st_size,"recon extent")
            rec=digest_file(yuv)
            for dec in ("libdav1d","libaom-av1"):
                target=out/(dec+".yuv")
                subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v",dec,"-i",str(ivf),"-pix_fmt","yuv420p","-f","rawvideo",str(target)],check=True,timeout=90)
                need(digest_file(target)==rec,"dual decode");target.unlink()
            result=dict(status="ACTUAL_NATIVE_CAPACITY",lanes=n,frames=240,gop=2,elapsed_ns=elapsed,fps=240e9/elapsed,
                ivf_sha256=digest_file(ivf),recon_sha256=rec,encoded_bytes=ivf.stat().st_size,dual_decode_exact=True,
                mean_sampled_gpu_percent=sum(q["gpu_percent"] for q in active)/len(active),peak_sampled_gpu_percent=max(q["gpu_percent"] for q in active),
                peak_process_bytes=max(q["bytes"] for q in active),active_samples=len(active),
                resource_sha256=digest_file(out/"encode.resource.json"),formal_authority=False,default_promotion=False)
            if n==3:
                b=json.loads((root/"2"/"report.json").read_text())
                need(all(b[k]==result[k] for k in ("ivf_sha256","recon_sha256","encoded_bytes","frames","gop")),"same native work")
                result["ratio_to_2"]=result["fps"]/b["fps"]
            with (out/"report.json").open("x") as f:json.dump(result,f,sort_keys=True)
            db.execute("UPDATE attempts SET status='PASS' WHERE lanes=?",(n,))
            print(json.dumps(result,sort_keys=True),flush=True)
        except BaseException:
            db.execute("UPDATE attempts SET status='FAIL' WHERE lanes=?",(n,));raise

if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--plan",required=True);ap.add_argument("--pin",required=True);ap.add_argument("--lanes",type=int,choices=(2,3),required=True);run(ap.parse_args())
