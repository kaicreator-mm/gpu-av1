"""One affected native GOP40 GPU observation; reuse retained CPU reference, no pair replay."""
import hashlib,json,os,sqlite3,subprocess,time,threading
from pathlib import Path
from unittest.mock import patch
import panel_host
from panel_host import PanelHost,load_witness,cgroup,check_limits,gpu_idle,gpu_sample,child
from schedule_portfolio import need
from stream_output import digest_file

def run(plan_path,pin):
    p=json.loads(Path(plan_path).read_text())
    need(digest_file(Path(plan_path))==pin and p["frames"]==120 and p["gop"]==40 and p["lanes"]==3 and p["max_starts"]==1 and not p["formal54"],"plan scope")
    def asset(k):
        a=p[k]; q=Path(a["path"])
        need(q.resolve()==q and digest_file(q)==a["sha256"],"pinned "+k)
        return q
    mode=p.get("mode","encode-numeric-gop-refill-stream")
    need(mode in ("encode-numeric-gop-refill-stream","encode-numeric-gop-depth-stream","encode-numeric-gop-compact-stream","encode-numeric-gop-persistent-stream","encode-numeric-gop-wide-stream"),"explicit native mode")
    need(asset("runner")==Path(__file__).resolve(),"runner identity")
    exe,alg,source,cubin,witness,cpu_ivf,cpu_recon=[asset(k) for k in ("binary","algorithm","source","cubin","witness","cpu_ivf","cpu_recon")]
    need(source.stat().st_size==120*1920*1080*3//2,"source extent")
    root=Path(p["output"]); need(not root.exists(),"no replay")
    check_limits(cgroup(),cpus=(0,1,2))
    host=PanelHost(load_witness(witness),timeout=180,diagnostic_cpus=(0,1,2))
    with host.lease():
        free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True,timeout=5).strip())
        need(free>=4096,"live headroom")
        host.admit(dict(scope="R8_E02_NATIVE_BBB120_GOP40",lanes=3))
        root.mkdir(mode=0o700)
        with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
            db.execute("PRAGMA synchronous=FULL")
            db.execute("CREATE TABLE attempts(pin TEXT PRIMARY KEY,status TEXT)")
            db.execute("INSERT INTO attempts VALUES(?,'STARTED')",(pin,))
            try:
                samples=[]; errors=[]; stop=threading.Event(); abort=threading.Event()
                def monitor():
                    while not stop.wait(.5):
                        try:
                            q=gpu_sample(cgroup()["path"],(1,1<<30))
                            u=subprocess.check_output(["nvidia-smi","--query-gpu=utilization.gpu","--format=csv,noheader,nounits"],text=True,timeout=3)
                            samples.append(dict(q,gpu_percent=int(u.strip())))
                        except BaseException as e:
                            errors.append(str(e)); abort.set(); return
                worker=threading.Thread(target=monitor,daemon=True)
                cmd=[str(exe),mode,str(alg),str(source),str(root/"encode"),"120","1920","1080","3","40",str(cubin)]
                t=time.monotonic_ns(); worker.start()
                try:
                    with patch.object(panel_host,"child",lambda cmd,log,timeout,cancel=None:child(cmd,log,timeout,abort)):
                        with (root/"encode.log").open("x") as log: host.invoke(cmd,log)
                finally:
                    stop.set(); worker.join()
                    with (root/"gpu-samples.json").open("x") as f: json.dump(dict(samples=samples,errors=errors),f,sort_keys=True)
                elapsed=time.monotonic_ns()-t
                gpu_idle()
                res=json.loads((root/"encode.resource.json").read_text())
                need(res["status"]=="SCOPED_RESOURCE_PASS" and res["window"]["swap_out_pages"]==0 and res["after"]["swap_current"]==0,"resource completion")
            except BaseException:
                db.execute("UPDATE attempts SET status='FAIL' WHERE pin=?",(pin,));raise
    # CPU-only decode after releasing the shared physical lease.
    with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
        try:
            out=root/"encode"; ivf=out/"encoded.ivf"; recon=out/"recon.yuv"
            ivf_hash=digest_file(ivf); recon_hash=digest_file(recon)
            need(ivf_hash==digest_file(cpu_ivf) and recon_hash==digest_file(cpu_recon),"same native CPU strategy exact")
            for dec in ("libdav1d","libaom-av1"):
                target=root/(dec+".yuv")
                subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v",dec,"-i",str(ivf),"-pix_fmt","yuv420p","-f","rawvideo",str(target)],check=True,timeout=90)
                need(digest_file(target)==recon_hash,"fresh dual decode");target.unlink()
            metrics=json.loads((out/"continuous-numeric-metrics.json").read_text())
            wide=mode=="encode-numeric-gop-wide-stream"
            if p.get("direct_pinned_publication",False):
                need(wide and metrics.get("direct_pinned_publication") is True,"direct pinned publication receipt")
            persistent=wide or mode=="encode-numeric-gop-persistent-stream"
            need(metrics["sessions"]==(3 if persistent else 120) and metrics["requests"]>0 and metrics["launches"]>0,"actual native metrics")
            if persistent:
                need(metrics["persistent_frame_session"] and metrics["frames_retired"]==120 and metrics["physical_closes"]==3 and metrics["frame_advances"]==117 and metrics["pool_uploads"]==120 and not metrics["cross_frame_pixel_residency"],"persistent exact lifecycle")
            if mode in ("encode-numeric-gop-compact-stream","encode-numeric-gop-persistent-stream","encode-numeric-gop-wide-stream"):
                base=json.loads(asset("baseline_report").read_text())["metrics"]
                need(metrics["compact_return"] and metrics["inter"]["regions"]==base["inter"]["regions"] and (metrics["requests"]==base["requests"] if not wide else metrics["numeric_group_sb"]==8 and metrics["requests"]<base["requests"]) and metrics["commits"]==base["commits"],"same compact work")
                expected=(base["inter"]["d2h_bytes"]+116*base["inter"]["regions"])//2
                need(metrics["inter"]["d2h_bytes"]==expected and metrics["key"]["d2h_bytes"]==base["key"]["d2h_bytes"] and metrics["d2h_bytes"]==expected+base["key"]["d2h_bytes"],"actual compact DMA extent")
            active=[q for q in samples if q["processes"]]
            need(active and not errors,"actual GPU samples")
            report=dict(mode=mode,frames=120,gop=40,lanes=3,service_ns=elapsed,fps=120e9/elapsed,metrics=metrics,ivf_sha256=ivf_hash,recon_sha256=recon_hash,dual_decode_exact=True,mean_sampled_gpu_percent=sum(q["gpu_percent"] for q in active)/len(active),peak_sampled_gpu_percent=max(q["gpu_percent"] for q in active),peak_gpu_bytes=max(q["bytes"] for q in active),resource_sha256=digest_file(root/"encode.resource.json"),formal_authority=False,default_promotion=False)
            with (root/"report.json").open("x") as f: json.dump(report,f,sort_keys=True)
            db.execute("UPDATE attempts SET status='PASS' WHERE pin=?",(pin,))
        except BaseException:
            db.execute("UPDATE attempts SET status='FAIL' WHERE pin=?",(pin,));raise

if __name__=="__main__":
    import sys
    run(sys.argv[1],sys.argv[2])
