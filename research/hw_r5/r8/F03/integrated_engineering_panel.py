"""F03 exact integrated engineering candidate affected physical verification."""
import fcntl,hashlib,json,os,subprocess,sys
from pathlib import Path
from contextlib import contextmanager
import panel_host
from schedule_portfolio import need
def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
@contextmanager
def queued_exclusive(shared=panel_host.SHARED,project=panel_host.PROJECT):
    with Path(shared).open("r+") as a,Path(project).open("r+") as b:
        print("WAIT_EXISTING_SHARED_LEASE",flush=True);fcntl.flock(a,fcntl.LOCK_EX);fcntl.flock(b,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for f,p in ((a,shared),(b,project)):
            x,y=os.fstat(f.fileno()),os.stat(p);need((x.st_dev,x.st_ino)==(y.st_dev,y.st_ino),"lease inode")
        yield
def run(path,pin):
    need(sha(path)==pin,"plan identity");p=json.loads(Path(path).read_text())
    need(p["source_head"]=="4e09a7f8e74df4f643f39dddedb490a48c670027" and not p["formal_authority"],"scope")
    def asset(a):
        q=Path(a["path"]);need(q.resolve()==q and sha(q)==a["sha256"],str(q));return q
    panel_host.exclusive=queued_exclusive
    root=Path(p["output"]);need(not root.exists(),"no replay")
    host=panel_host.PanelHost(panel_host.load_witness(asset(p["witness"])),timeout=120,diagnostic_cpus=(0,))
    with host.lease():
        need(asset(p["runner"])==Path(__file__).resolve(),"runner")
        exe,alg=(asset(p[k]) for k in ("binary","algorithm"))
        root.mkdir(mode=0o700)
        for case in p["cases"]:
            q=case["q"];need(q in (8,32,56,80,104,128,152,176,192,208,232,252),"Q scope")
            src,cubin=asset(case["source"]),asset(case["cubin"]);w,h=case["geometry"];frames=case["frames"];cpu_key=not 128<=q<=208
            ivf,recon=asset(case["ivf"]),asset(case["recon"])
            case_id=case["id"];need(case_id.isascii() and all(c.isalnum() or c=="-" for c in case_id),"case id")
            d=root/case_id;d.mkdir()
            host.admit(dict(scope="F03_INTEGRATED_ENGINEERING_SHORT",q=q,frames=frames))
            with (d/"encode.log").open("x") as f:host.invoke([str(exe),"encode-numeric-gop-wide-q-stream",str(alg),str(src),str(d/"gpu"),str(frames),str(w),str(h),"1",str(frames),str(cubin),str(q)],f)
            m=json.loads((d/"gpu/continuous-numeric-metrics.json").read_text())
            need(m["frames_retired"]==frames and m["cpu_key_frames"]==int(cpu_key) and m["gpu_frames"]==frames-int(cpu_key) and (m["key"]["batches"]==0 if cpu_key else m["key"]["batches"]>0) and m["inter"]["batches"]>0 and m["physical_closes"]==1 and m["frame_advances"]==frames-int(cpu_key)-1,"actual declared CPU-I/GPU-P or legacy I/P ownership")
            need(sha(d/"gpu/encoded.ivf")==sha(ivf) and sha(d/"gpu/recon.yuv")==sha(recon),"exact CPU/GPU output")
            for dec in ("libdav1d","libaom-av1"):
                target=d/(dec+".yuv")
                subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v",dec,"-i",str(d/"gpu/encoded.ivf"),"-pix_fmt","yuv420p","-f","rawvideo",str(target)],check=True,timeout=30)
                need(sha(target)==sha(recon),"fresh dual decode");target.unlink()
            r=json.loads((d/"encode.resource.json").read_text());need(r["status"]=="SCOPED_RESOURCE_PASS","resource")
            report=dict(q=q,status="SCOPED_HYBRID_Q_PASS" if cpu_key else "SCOPED_GPU_Q_PASS",case_id=case_id,source_scope=case["source_scope"],ivf_sha256=sha(ivf),recon_sha256=sha(recon),dual_decode_exact=True,metrics=m,resource_sha256=sha(d/"encode.resource.json"),formal_authority=False)
            with (d/"report.json").open("x") as f:json.dump(report,f,sort_keys=True)
            print(json.dumps(report),flush=True)
    panel_host.gpu_idle()
if __name__=="__main__":run(*sys.argv[1:])
