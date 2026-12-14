"""F04 exact integrated native engineering integration; no formal/holdout authority."""
import contextlib,fcntl,hashlib,json,os,pathlib,re,struct,subprocess,sys
import panel_host
from schedule_portfolio import need
Path=pathlib.Path
def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
@contextlib.contextmanager
def queued_exclusive(shared=panel_host.SHARED,project=panel_host.PROJECT):
    with Path(shared).open("r+") as a,Path(project).open("r+") as b:
        print("WAIT_EXISTING_SHARED_LEASE",flush=True)
        fcntl.flock(a,fcntl.LOCK_EX)
        fcntl.flock(b,fcntl.LOCK_EX|fcntl.LOCK_NB)
        for f,p in ((a,shared),(b,project)):
            x,y=os.fstat(f.fileno()),os.stat(p)
            need((x.st_dev,x.st_ino)==(y.st_dev,y.st_ino),"lease inode")
        yield
def negative(exe,alg,src,out,bad):
    out=Path(out)
    need(not out.exists() and not list(out.parent.glob(".gav1-r7-*")),"negative initial state")
    r=subprocess.run([exe,"encode-numeric-gop-wide-q-stream",alg,src,str(out),"9","1920","1080","2","4",bad,"252"],timeout=30)
    need(r.returncode!=0 and not out.exists() and not list(out.parent.glob(".gav1-r7-*")),"real CLI failure no publication/stage leak")
    print("INVALID_CUBIN_CLI_FAIL_CLOSED",flush=True)
def run(path,pin):
    need(sha(path)==pin,"plan hash")
    p=json.loads(Path(path).read_text())
    need(p["source_head"]=="463a530936cf52c43b5cbc918a1fe3499d297628" and not p["formal_authority"],"scope")
    def asset(a):
        v=Path(a["path"])
        need(v.is_absolute() and v.resolve()==v and sha(v)==a["sha256"],str(v))
        return v
    panel_host.exclusive=queued_exclusive
    host=panel_host.PanelHost(panel_host.load_witness(asset(p["witness"])),timeout=120,diagnostic_cpus=(0,1))
    root=Path(p["output"]);need(not root.exists(),"fresh output")
    with host.lease():
        need(asset(p["runner"])==Path(__file__).resolve(),"runner")
        exe,alg,cubin,src,fault,bad=(asset(p[k]) for k in ("binary","algorithm","cubin","source","fault_binary","bad_cubin"))
        root.mkdir(mode=0o700);rows=[]
        def invoke(name,cmd):
            d=root/name;d.mkdir()
            host.admit(dict(scope="F04_ENGINEERING_INTEGRATION",arm=name))
            log=d/"run.log"
            with log.open("x") as f:host.invoke(list(map(str,cmd)),f)
            r=json.loads((d/"run.resource.json").read_text())
            need(r["status"]=="SCOPED_RESOURCE_PASS" and r["window"]["swap_in_pages"]==r["window"]["swap_out_pages"]==r["after"]["swap_current"]==0,"strict resource")
            panel_host.gpu_idle()
            return d,dict(case=name,log_sha256=sha(log),resource_sha256=sha(d/"run.resource.json"),strict_swap_zero=True)
        for q,mode in ((208,"first"),(252,"second")):
            name=f"fault-{q}"
            d,row=invoke(name,["taskset","-c","0",fault,alg,src,cubin,mode,q])
            need("PASS wide compact P fault" in (d/"run.log").read_text() and "no_P_publication=1" in (d/"run.log").read_text(),"physical fault proof")
            row.update(status="PHYSICAL_FAULT_RETIREMENT_PASS",q=q,mode=mode,proof=(d/"run.log").read_text().strip());rows.append(row)
        name="invalid-cubin"
        d,row=invoke(name,[sys.executable,"-B",Path(__file__),"--negative",exe,alg,src,root/name/"unpublished",bad])
        need("INVALID_CUBIN_CLI_FAIL_CLOSED" in (d/"run.log").read_text(),"actual CLI negative proof")
        row.update(status="CLI_NO_PARTIAL_PUBLICATION_PASS");rows.append(row)
        for c in p["cases"]:
            q=c["q"];name=f"multi-{q}";cpu_key=q==252
            ivf,recon=asset(c["ivf"]),asset(c["recon"])
            d,row=invoke(name,[exe,"encode-numeric-gop-wide-q-stream",alg,src,root/name/"gpu",9,1920,1080,2,4,cubin,q])
            gpu=d/"gpu";m=json.loads((gpu/"continuous-numeric-metrics.json").read_text())
            need(m["frames_retired"]==9 and m["cpu_key_frames"]==(3 if cpu_key else 0) and m["gpu_frames"]==(6 if cpu_key else 9) and m["sessions"]==(2 if cpu_key else 3) and m["physical_closes"]==m["sessions"] and m["frame_advances"]==m["gpu_frames"]-m["sessions"] and m["pool_uploads"]==m["gpu_frames"] and m["requests"]>0 and m["launches"]>0 and m["inter"]["batches"]>0 and (m["key"]["batches"]==0 if cpu_key else m["key"]["batches"]>0),"exact multi-GOP ownership and retirement")
            log=(d/"run.log").read_text()
            peak=re.search(r"peak_in_flight=(\d+)",log)
            need(peak is not None and 1<=int(peak.group(1))<=3,"bounded GOP credit")
            data=(gpu/"encoded.ivf").read_bytes();off=32
            need(data[:4]==b"DKIF" and int.from_bytes(data[24:28],"little")==9,"IVF header")
            for i in range(9):
                n,ts=struct.unpack_from("<IQ",data,off);need(ts==i and 0<n<=50000,"packet order/size");off+=12+n
            need(off==len(data) and (gpu/"recon.yuv").stat().st_size==9*3110400,"stream extent")
            need(sha(gpu/"encoded.ivf")==sha(ivf) and sha(gpu/"recon.yuv")==sha(recon),"exact serial CPU vs GPU")
            for dec in ("libdav1d","libaom-av1"):
                target=d/(dec+".yuv")
                subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v",dec,"-i",str(gpu/"encoded.ivf"),"-pix_fmt","yuv420p","-f","rawvideo",str(target)],check=True,timeout=30)
                need(sha(target)==sha(recon),"fresh dual decode");target.unlink()
            need(not list(d.glob(".gav1-r7-*")) and not list(gpu.glob("gop-*")),"private spool retirement")
            row.update(status="MULTIGOP_EXACT_RECOVERY_PASS",q=q,ivf_sha256=sha(ivf),recon_sha256=sha(recon),metrics=m,peak_in_flight=int(peak.group(1)),dual_decode_exact=True);rows.append(row)
            print(json.dumps(row),flush=True)
        panel_host.gpu_idle()
        report=dict(status="SCOPED_ENGINEERING_INTEGRATION_PASS",source_head=p["source_head"],plan_sha256=pin,formal_authority=False,rows=rows)
        with (root/"report.json").open("x") as f:json.dump(report,f,sort_keys=True)
        print(report["status"],flush=True)
if __name__=="__main__":
    if sys.argv[1]=="--negative":negative(*sys.argv[2:])
    else:run(*sys.argv[1:])
