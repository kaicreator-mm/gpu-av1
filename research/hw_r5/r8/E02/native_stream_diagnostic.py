"""First actual native resident CLI continuous-stream diagnostic.
Existing PanelHost owns GPU admission. No CUDA work in Python; no formal authority.
"""
import argparse,json,sqlite3,subprocess,time,threading,os,hashlib
from pathlib import Path
from schedule_portfolio import need
from stream_output import digest_file
from panel_host import PanelHost,load_witness,cgroup,check_limits,gpu_idle,gpu_sample

def pin(r):
    p=Path(r["path"]);need(p.is_absolute() and p.resolve()==p and digest_file(p)==r["sha256"],"asset "+str(p));return p

def main(a):
    plan=Path(a.plan);need(digest_file(plan)==a.pin,"plan identity")
    p=json.loads(plan.read_text())
    need(p["schema"]=="r8.e02.native-stream.v1" and p["frames"]==48 and p["lanes"]==2 and p["max_gpu_starts"]==1 and p["formal54"]==0,"diagnostic scope")
    need(pin(p["runner"])==Path(__file__).resolve(),"runner pin")
    exe,alg,src,cubin,witness=[pin(p[k]) for k in ("binary","algorithm","source","cubin","witness")]
    root=Path(p["output"]);need(not root.exists() and src.stat().st_size==48*1920*1080*3//2,"input/output extent")
    check_limits(cgroup(),cpus=(0,1))
    args=[str(alg),str(src),"",str(p["frames"]),"1920","1080","2"]
    pre=[str(exe),"resident-preflight",*args,str(cubin)];pre[4]=str(root)
    subprocess.run(pre,check=True,timeout=15)
    root.mkdir(mode=0o700)
    def command(mode,folder):
        cmd=[str(exe),mode,*args];cmd[4]=str(folder)
        return cmd+([str(cubin)] if mode=="encode-resident-ip-stream" else [])
    with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
        db.execute("PRAGMA synchronous=FULL");db.execute("CREATE TABLE attempts(arm TEXT PRIMARY KEY,status TEXT)")
        db.execute("CREATE TABLE authority(pin TEXT PRIMARY KEY)");db.execute("INSERT INTO authority VALUES(?)",(a.pin,))
        db.execute("INSERT INTO attempts VALUES('CPU','STARTED')")
        try:
            t=time.monotonic_ns()
            with (root/"CPU.log").open("x") as log:subprocess.run(command("encode-declared-refill-stream",root/"CPU"),stdout=log,stderr=subprocess.STDOUT,check=True,timeout=90)
            cpu_ns=time.monotonic_ns()-t
            db.execute("UPDATE attempts SET status='PASS' WHERE arm='CPU'")
        except BaseException:
            db.execute("UPDATE attempts SET status='FAIL' WHERE arm='CPU'");raise
        host=PanelHost(load_witness(witness),timeout=120,diagnostic_cpus=(0,1))
        samples=[];errors=[];stop=threading.Event()
        with host.lease():
            free=int(subprocess.check_output(["nvidia-smi","--query-gpu=memory.free","--format=csv,noheader,nounits"],text=True,timeout=5).strip())
            need(free>=2048,"GPU headroom")
            host.admit(dict(scope="R8_E02_NATIVE_BBB48_GOP2_2_LANES"))
            db.execute("INSERT INTO attempts VALUES('GPU','STARTED')")
            def monitor():
                while not stop.wait(.5):
                    try:
                        q=gpu_sample(cgroup()["path"],(1,1<<30))
                        u=subprocess.check_output(["nvidia-smi","--query-gpu=utilization.gpu,memory.used","--format=csv,noheader,nounits"],text=True,timeout=3)
                        util,mem=map(int,u.strip().split(","));samples.append(dict(**q,gpu_percent=util,memory_mib=mem))
                    except BaseException as e:errors.append(str(e));return
            worker=threading.Thread(target=monitor,daemon=True)
            try:
                t=time.monotonic_ns();worker.start()
                try:
                    with (root/"GPU.log").open("x") as log:host.invoke(command("encode-resident-ip-stream",root/"GPU"),log)
                finally:
                    stop.set();worker.join()
                    with (root/"gpu-samples.json").open("x") as f:json.dump(dict(samples=samples,errors=errors),f,sort_keys=True)
                gpu_ns=time.monotonic_ns()-t;gpu_idle()
                need(samples and not errors and any(q["processes"]==1 for q in samples),"actual GPU sample")
                res=json.loads((root/"GPU.resource.json").read_text())
                need(res["status"]=="SCOPED_RESOURCE_PASS" and res["window"]["swap_out_pages"]==0 and res["after"]["swap_current"]==0,"resource retirement")
                # Release GPU lease before CPU-only decoding.
            except BaseException:
                db.execute("UPDATE attempts SET status='FAIL' WHERE arm='GPU'");raise
        try:
            results={}
            for arm in ("CPU","GPU"):
                folder=root/arm;ivf=folder/"encoded.ivf";yuv=folder/"recon.yuv"
                need(yuv.stat().st_size==src.stat().st_size,"recon extent")
                for decoder in ("libdav1d","libaom-av1"):
                    out=folder/(decoder+".yuv")
                    subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v",decoder,"-i",str(ivf),"-pix_fmt","yuv420p","-f","rawvideo",str(out)],check=True,timeout=60)
                    need(digest_file(out)==digest_file(yuv),"actual dual decode "+arm);out.unlink()
                results[arm]=dict(ivf=digest_file(ivf),recon=digest_file(yuv),bytes=ivf.stat().st_size)
            need(results["CPU"]==results["GPU"],"same native strategy exact output")
            active=[q for q in samples if q["processes"]]
            r=dict(status="ACTUAL_NATIVE_RESIDENT_STREAM_SCOPED",frames=48,gop=2,lanes=2,cpu_ns=cpu_ns,gpu_ns=gpu_ns,
                cpu_fps=48e9/cpu_ns,gpu_fps=48e9/gpu_ns,results=results,dual_decode_exact=True,
                gpu_samples=len(active),mean_sampled_gpu_percent=sum(q["gpu_percent"] for q in active)/len(active),
                max_sampled_gpu_percent=max(q["gpu_percent"] for q in active),peak_process_bytes=max(q["bytes"] for q in active),
                resource_sha256=digest_file(root/"GPU.resource.json"),formal_authority=False,default_promotion=False,
                scope="native fixed GLOBALMV GOP2; not rolling motion or E01 long-window qualification; single same-work observation")
            with (root/"report.json").open("x") as f:json.dump(r,f,sort_keys=True)
            db.execute("UPDATE attempts SET status='PASS' WHERE arm='GPU'")
            print(json.dumps(r,sort_keys=True),flush=True)
        except BaseException:
            db.execute("UPDATE attempts SET status='FAIL' WHERE arm='GPU'");raise
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--plan",required=True);ap.add_argument("--pin",required=True);main(ap.parse_args())
