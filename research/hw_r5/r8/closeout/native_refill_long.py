"""Native 720-frame continuous refill regression, two already admitted tuning clips.
Composite diagnostic only: no sealed source or formal qualification.
"""
import hashlib,json,subprocess,sys,time
from pathlib import Path
from panel_host import PanelHost,load_witness,gpu_idle
from schedule_portfolio import need
def sha(p):
    with Path(p).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def run(path,pin):
    need(sha(path)==pin,"plan identity");p=json.loads(Path(path).read_text())
    need(p["head"]=="12ad8d2af01105be3a294a15a82e049859473672" and p["frames"]==720 and p["gop"]==120 and p["lanes"]==3 and p["formal_authority"] is False,"scope")
    def asset(k):
        a=p[k];q=Path(a["path"]);need(q.resolve()==q and sha(q)==a["sha256"],k);return q
    need(asset("runner")==Path(__file__).resolve(),"runner")
    exe,alg,source,cubin,witness=map(asset,("binary","algorithm","source","cubin","witness"))
    a,b=map(asset,("bbb","bigora"));size=360*1920*1080*3//2
    need(a.stat().st_size==b.stat().st_size==size and source.stat().st_size==2*size,"extent")
    with source.open("rb") as f:
        for clip in (a,b):
            h=hashlib.sha256()
            for _ in range(360):
                data=f.read(1920*1080*3//2);need(len(data)==1920*1080*3//2,"frame");h.update(data)
            need(h.hexdigest()==sha(clip),"segment lineage")
    root=Path(p["output"]);need(not root.exists(),"no replay");root.mkdir(mode=0o700)
    host=PanelHost(load_witness(witness),timeout=240,diagnostic_cpus=(0,1,2))
    with host.lease():
        host.admit(dict(scope="R8_NATIVE_LONG_REFILL",frames=720))
        t=time.monotonic_ns()
        with (root/"encode.log").open("x") as log:
            host.invoke([str(exe),"encode-numeric-gop-wide-stream",str(alg),str(source),str(root/"encode"),"720","1920","1080","3","120",str(cubin)],log)
        elapsed=time.monotonic_ns()-t;gpu_idle()
    r=json.loads((root/"encode.resource.json").read_text())
    need(r["status"]=="SCOPED_RESOURCE_PASS" and r["window"]["swap_out_pages"]==0 and r["after"]["swap_current"]==0,"resource")
    d=root/"encode";m=json.loads((d/"continuous-numeric-metrics.json").read_text())
    need(m["frames_retired"]==720 and m["sessions"]==6 and m["physical_closes"]==6 and m["frame_advances"]==714 and m["pool_uploads"]==720 and m["direct_pinned_publication"],"actual refill lifecycle")
    ivf=d/"encoded.ivf";y=d/"recon.yuv";rh=sha(y)
    need(y.stat().st_size==2*size,"output extent")
    with ivf.open("rb") as f:
        header=f.read(32);need(header[:4]==b"DKIF","ivf")
        for i in range(720):
            h=f.read(12);need(len(h)==12 and int.from_bytes(h[4:],"little")==i,"ordered global timestamp")
            n=int.from_bytes(h[:4],"little");need(n>0 and len(f.read(n))==n,"packet")
        need(not f.read(1),"extra packet")
    for dec in ("libdav1d","libaom-av1"):
        target=root/(dec+".yuv")
        subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v",dec,"-i",str(ivf),"-pix_fmt","yuv420p","-f","rawvideo",str(target)],check=True,timeout=120)
        need(sha(target)==rh,"fresh exact dual decode");target.unlink()
    report=dict(scope="720-frame two-source composite; no continuous single-source or formal claim",frames=720,gop=120,lanes=3,segments=[p["bbb"]["sha256"],p["bigora"]["sha256"]],service_fps=720e9/elapsed,ivf_sha256=sha(ivf),recon_sha256=rh,dual_decode_exact=True,metrics=m,resource_sha256=sha(root/"encode.resource.json"),formal_authority=False)
    with (root/"report.json").open("x") as f:json.dump(report,f,sort_keys=True)
if __name__=="__main__":run(*sys.argv[1:])
