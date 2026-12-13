"""One bounded E01 native capacity pair; prior rolling failures stay immutable."""
import hashlib,json,os,sqlite3,subprocess,sys,threading,time
from pathlib import Path
from unittest.mock import patch
import panel_host
from panel_host import PanelHost,load_witness,cgroup,check_limits,gpu_idle,gpu_sample,child
from schedule_portfolio import need
from stream_output import digest_file

def run(path,pin,lanes,check=False):
    p=json.loads(Path(path).read_text())
    need(digest_file(Path(path))==pin and p["frames"]==360 and p["gop"]==120 and p["lanes"]==[2,3] and p["formal54"]==0 and p["prior_charged"]==2 and p["max_new_starts"]==2,"finite scope")
    def asset(k):
        a=p[k]; q=Path(a["path"])
        need(q.resolve()==q and digest_file(q)==a["sha256"],"pinned "+k);return q
    need(asset("runner")==Path(__file__).resolve(),"runner identity")
    exe,alg,source,cubin,witness=[asset(k) for k in ("binary","algorithm","source","cubin","witness")]
    for k,expected in (("prior_A",[("A","FAIL")]),("prior_rolling",[(2,"FAIL")])):
        with sqlite3.connect(asset(k).as_uri()+"?mode=ro",uri=True) as db:
            column="arm" if k=="prior_A" else "lanes"
            need(db.execute("SELECT "+column+",status FROM attempts").fetchall()==expected,"inherited charges")
    need(source.stat().st_size==360*1920*1080*3//2,"source extent")
    need(lanes in (2,3),"capacity arm")
    root=Path(p["output"])
    if check:
        print(json.dumps(dict(preflight=True,frames=360,lanes=lanes,source=str(source),max_total_charged=4,dispatch=False)));return
    check_limits(cgroup(),cpus=tuple(range(lanes)))
    host=PanelHost(load_witness(witness),timeout=240,diagnostic_cpus=tuple(range(lanes)),scoped_long_frames=360)
    out=root/str(lanes)
    with host.lease():
        free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True,timeout=5).strip())
        need(free>=4096,"live headroom")
        host.admit(dict(scope="R8_E01_NATIVE_BBB360_GOP120",lanes=lanes))
        root.mkdir(mode=0o700,exist_ok=True)
        with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("CREATE TABLE IF NOT EXISTS authority(pin TEXT PRIMARY KEY)")
            db.execute("INSERT OR IGNORE INTO authority VALUES(?)",(pin,))
            need(db.execute("SELECT pin FROM authority").fetchall()==[(pin,)],"ledger identity")
            db.execute("CREATE TABLE IF NOT EXISTS attempts(lanes INTEGER PRIMARY KEY,status TEXT)")
            need(db.execute("SELECT lanes,status FROM attempts ORDER BY lanes").fetchall()==([] if lanes==2 else [(2,"PASS")]),"bounded sequence")
            need(not out.exists(),"no replay");out.mkdir(mode=0o700)
            db.execute("INSERT INTO attempts VALUES(?,'STARTED')",(lanes,))
            try:
                samples=[];errors=[];stop=threading.Event();abort=threading.Event()
                def monitor():
                    while not stop.wait(.5):
                        try:
                            q=gpu_sample(cgroup()["path"],(1,1<<30))
                            u=subprocess.check_output(["nvidia-smi","--query-gpu=utilization.gpu","--format=csv,noheader,nounits"],text=True,timeout=3)
                            samples.append(dict(q,gpu_percent=int(u.strip())))
                        except BaseException as e:
                            errors.append(str(e));abort.set();return
                worker=threading.Thread(target=monitor,daemon=True)
                cmd=[str(exe),"encode-numeric-gop-wide-stream",str(alg),str(source),str(out/"encode"),"360","1920","1080",str(lanes),"120",str(cubin)]
                t=time.monotonic_ns();worker.start()
                try:
                    with patch.object(panel_host,"child",lambda cmd,log,timeout,cancel=None:child(cmd,log,timeout,abort)):
                        with (out/"encode.log").open("x") as log:host.invoke(cmd,log)
                finally:
                    stop.set();worker.join()
                    with (out/"gpu-samples.json").open("x") as f:json.dump(dict(samples=samples,errors=errors),f,sort_keys=True)
                elapsed=time.monotonic_ns()-t;gpu_idle()
                res=json.loads((out/"encode.resource.json").read_text())
                need(res["status"]=="SCOPED_RESOURCE_PASS" and res["window"]["swap_out_pages"]==0 and res["after"]["swap_current"]==0,"resource completion")
            except BaseException:
                db.execute("UPDATE attempts SET status='FAIL' WHERE lanes=?",(lanes,));raise
    with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
        try:
            ivf=out/"encode/encoded.ivf";recon=out/"encode/recon.yuv"
            ih,rh=digest_file(ivf),digest_file(recon)
            for dec in ("libdav1d","libaom-av1"):
                target=out/(dec+".yuv")
                subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v",dec,"-i",str(ivf),"-pix_fmt","yuv420p","-f","rawvideo",str(target)],check=True,timeout=120)
                need(digest_file(target)==rh,"fresh dual decode");target.unlink()
            m=json.loads((out/"encode/continuous-numeric-metrics.json").read_text())
            need(m["frames_retired"]==360 and m["sessions"]==3 and m["physical_closes"]==3 and m["frame_advances"]==357 and m["pool_uploads"]==360 and m["numeric_group_sb"]==8 and m["direct_pinned_publication"] and m["compact_return"],"native lifecycle")
            active=[q for q in samples if q["processes"]];need(active and not errors,"GPU samples")
            r=dict(lanes=lanes,frames=360,gop=120,service_ns=elapsed,fps=360e9/elapsed,ivf_sha256=ih,recon_sha256=rh,dual_decode_exact=True,metrics=m,mean_sampled_gpu_percent=sum(q["gpu_percent"] for q in active)/len(active),peak_sampled_gpu_percent=max(q["gpu_percent"] for q in active),peak_gpu_bytes=max(q["bytes"] for q in active),resource_sha256=digest_file(out/"encode.resource.json"),formal_authority=False,scope="native fixed GLOBALMV only")
            if lanes==3:
                a=json.loads((root/"2/report.json").read_text())
                need(all(r[k]==a[k] for k in ("ivf_sha256","recon_sha256")) and all(m[k]==a["metrics"][k] for k in ("regions","requests","commits","h2d_bytes","d2h_bytes")),"same-work capacity")
                r["ratio_to_2"]=r["fps"]/a["fps"];r["selected_lanes"]=3 if r["fps"]>a["fps"] else 2
            with (out/"report.json").open("x") as f:json.dump(r,f,sort_keys=True)
            db.execute("UPDATE attempts SET status='PASS' WHERE lanes=?",(lanes,))
        except BaseException:
            db.execute("UPDATE attempts SET status='FAIL' WHERE lanes=?",(lanes,));raise

if __name__=="__main__":
    run(sys.argv[1],sys.argv[2],int(sys.argv[3]),"--check" in sys.argv[4:])
