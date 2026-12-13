"""Long-window native capacity diagnostic. Existing PanelHost owns admission.
Fresh service per arm; immutable historical failures are evidence, not quotas.
Not full-motion qualification or formal promotion.
"""
import hashlib,json,sqlite3,subprocess,sys,threading,time
from pathlib import Path
from unittest.mock import patch
import panel_host
from panel_host import PanelHost,load_witness,cgroup,check_limits,gpu_idle,gpu_sample,child
from schedule_portfolio import need
from stream_output import digest_file
HEAD="12ad8d2af01105be3a294a15a82e049859473672"
N=360
def compare(a,b):
    need(a["lanes"]==2 and b["lanes"]==3 and a["frames"]==b["frames"]==N and a["gop"]==b["gop"]==120,"same extent")
    need(all(a[k]==b[k] for k in ("source_sha256","ivf_sha256","recon_sha256")),"same output")
    need(a["dual_decode_exact"] and b["dual_decode_exact"],"decode")
    need(all(a["metrics"][k]==b["metrics"][k] for k in ("regions","requests","commits","h2d_bytes","d2h_bytes")),"same work")
    need(a["fps"]>0 and b["fps"]>0,"measured service")
    # Measured advisory only; <= 3% gain is not enough to displace safe baseline.
    ratio=b["fps"]/a["fps"]
    return dict(status="NATIVE_CAPACITY_ADVISORY",ratio_to_2=ratio,preferred_lanes=3 if ratio>1.03 else 2,minimum_gain_for_advice=.03,full_motion_qualified=False,formal_authority=False)
def self_test():
    a=dict(lanes=2,frames=N,gop=120,source_sha256="s",ivf_sha256="i",recon_sha256="r",dual_decode_exact=True,fps=10.,metrics={k:1 for k in ("regions","requests","commits","h2d_bytes","d2h_bytes")})
    b=dict(a,lanes=3,fps=12.)
    need(compare(a,b)["preferred_lanes"]==3,"gain")
    need(compare(a,dict(b,fps=10.2))["preferred_lanes"]==2,"small gain")
    for bad in (dict(b,recon_sha256="x"),dict(b,dual_decode_exact=False),dict(b,frames=359),dict(b,metrics=dict(b["metrics"],requests=2)),dict(b,fps=0)):
        try:compare(a,bad)
        except ValueError:continue
        raise AssertionError("accepted mismatch")
    print("PASS 7 capacity comparison contracts")
def run(path,pin,mode):
    need(digest_file(Path(path))==pin,"plan identity")
    p=json.loads(Path(path).read_text())
    need(p["source_head"]==HEAD and p["frames"]==N and p["gop"]==120 and p["lanes"]==[2,3] and p["formal54"]==0,"scope")
    def asset(k):
        a=p[k];q=Path(a["path"]);need(q.is_absolute() and q.resolve()==q and digest_file(q)==a["sha256"],k);return q
    need(asset("runner")==Path(__file__).resolve(),"runner")
    exe,alg,source,cubin,witness=[asset(k) for k in ("binary","algorithm","source","cubin","witness")]
    for k,col,expected in (("prior_A","arm",[("A","FAIL")]),("prior_rolling","lanes",[(2,"FAIL")]),("prior_native","lanes",[(2,"FAIL")])):
        with sqlite3.connect(asset(k).as_uri()+"?mode=ro&immutable=1",uri=True) as db:
            need(db.execute("SELECT "+col+",status FROM attempts").fetchall()==expected,"historical ledger")
    need(source.stat().st_size==N*1920*1080*3//2,"source extent")
    if mode=="--check":
        self_test();print("PREFLIGHT PASS; no dispatch");return
    lanes=int(mode);need(lanes in (2,3),"arm")
    need(p.get("owner_resource_first")=="#28/7673526301","research policy")
    cg=cgroup();check_limits(cg,cpus=tuple(range(lanes)))
    host=PanelHost(load_witness(witness),timeout=240,diagnostic_cpus=tuple(range(lanes)),scoped_long_frames=360)
    root=Path(p["output"]);root.mkdir(mode=0o700,exist_ok=True);out=root/str(lanes)
    with sqlite3.connect(root/"attempts.sqlite",isolation_level=None) as db:
        db.execute("PRAGMA synchronous=FULL")
        db.execute("CREATE TABLE IF NOT EXISTS authority(pin TEXT PRIMARY KEY)")
        db.execute("INSERT OR IGNORE INTO authority VALUES(?)",(pin,))
        need(db.execute("SELECT pin FROM authority").fetchall()==[(pin,)],"plan binding")
        db.execute("CREATE TABLE IF NOT EXISTS attempts(lanes INTEGER PRIMARY KEY,cgroup TEXT UNIQUE,status TEXT)")
        with host.lease():
            host.admit(dict(scope="R8_F02_NATIVE_LONG_CAPACITY",lanes=lanes))
            db.execute("BEGIN IMMEDIATE")
            try:
                rows=db.execute("SELECT lanes,cgroup,status FROM attempts").fetchall()
                need(not rows if lanes==2 else len(rows)==1 and rows[0][0]==2 and rows[0][2]=="PASS" and rows[0][1]!=cg["path"],"fresh service and safe baseline")
                need(not out.exists(),"no replay");out.mkdir(mode=0o700)
                db.execute("INSERT INTO attempts VALUES(?,?,'STARTED')",(lanes,cg["path"]));db.execute("COMMIT")
            except BaseException:db.execute("ROLLBACK");raise
            samples=[];errors=[];stop=threading.Event();abort=threading.Event()
            base=Path("/sys/fs/cgroup")/cg["path"].lstrip("/")
            def monitor():
                while not stop.wait(.5):
                    try:
                        x=gpu_sample(cg["path"],(1,1<<30))
                        stat=dict(v.split() for v in (base/"memory.stat").read_text().splitlines())
                        x.update(current=int((base/"memory.current").read_text()),anon=int(stat["anon"]),file=int(stat["file"]))
                        x["gpu_percent"]=int(subprocess.check_output(["nvidia-smi","--query-gpu=utilization.gpu","--format=csv,noheader,nounits"],text=True,timeout=3).strip())
                        samples.append(x)
                    except BaseException as e:errors.append(str(e));abort.set();return
            try:
                worker=threading.Thread(target=monitor,daemon=True);t=time.monotonic_ns();worker.start()
                cmd=[str(exe),"encode-numeric-gop-wide-stream",str(alg),str(source),str(out/"encode"),str(N),"1920","1080",str(lanes),"120",str(cubin)]
                try:
                    with patch.object(panel_host,"child",lambda cmd,log,timeout,cancel=None:child(cmd,log,timeout,abort)):
                        with (out/"encode.log").open("x") as log:host.invoke(cmd,log)
                finally:
                    stop.set();worker.join()
                    with (out/"samples.json").open("x") as f:json.dump(dict(samples=samples,errors=errors),f,sort_keys=True)
                elapsed=time.monotonic_ns()-t;gpu_idle()
                res=json.loads((out/"encode.resource.json").read_text())
                need(res["status"]=="SCOPED_RESOURCE_PASS" and res["window"]["swap_out_pages"]==0 and res["after"]["swap_current"]==0 and not errors,"resource")
            except BaseException:db.execute("UPDATE attempts SET status='FAIL' WHERE lanes=?",(lanes,));raise
        try:
            ivf=out/"encode/encoded.ivf";recon=out/"encode/recon.yuv";ih,rh=digest_file(ivf),digest_file(recon)
            for decoder in ("libdav1d","libaom-av1"):
                target=out/(decoder+".yuv")
                subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v",decoder,"-i",str(ivf),"-pix_fmt","yuv420p","-f","rawvideo",str(target)],check=True,timeout=120)
                need(digest_file(target)==rh,"dual decode");target.unlink()
            m=json.loads((out/"encode/continuous-numeric-metrics.json").read_text())
            need(m["frames_retired"]==N and m["sessions"]==3 and m["physical_closes"]==3 and m["frame_advances"]==357 and m["pool_uploads"]==N and m["numeric_group_sb"]==8 and m["direct_pinned_publication"],"lifecycle")
            active=[s for s in samples if s["processes"]];need(active,"actual GPU observation")
            r=dict(lanes=lanes,frames=N,gop=120,source_sha256=p["source"]["sha256"],fps=N*1e9/elapsed,ivf_sha256=ih,recon_sha256=rh,dual_decode_exact=True,metrics=m,mean_sampled_gpu_percent=sum(s["gpu_percent"] for s in active)/len(active),peak_gpu_bytes=max(s["bytes"] for s in active),formal_authority=False)
            if lanes==3:r["comparison"]=compare(json.loads((root/"2/report.json").read_text()),r)
            with (out/"report.json").open("x") as f:json.dump(r,f,sort_keys=True)
            db.execute("UPDATE attempts SET status='PASS' WHERE lanes=?",(lanes,))
        except BaseException:db.execute("UPDATE attempts SET status='FAIL' WHERE lanes=?",(lanes,));raise
if __name__=="__main__":
    if sys.argv[1:]==["--self-test"]:self_test()
    else:run(*sys.argv[1:])
