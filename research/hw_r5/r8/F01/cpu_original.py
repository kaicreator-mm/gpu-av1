"""Actual inherited Q208 native CPU I/P regression, no physical CUDA authority."""
import hashlib,json,subprocess,time,sys,os
from pathlib import Path

def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def pin(ref):
    p=Path(ref["path"]);need(p.is_absolute() and p.resolve()==p and sha(p)==ref["sha256"],"asset "+str(p));return p
def main(plan,pin_sha):
    p=json.loads(pin(dict(path=plan,sha256=pin_sha)).read_text())
    need(p["schema"]=="r8.f01.original-cpu.v1" and not p["formal54"],"scope")
    need(pin(p["runner"])==Path(__file__).resolve(),"runner")
    source=Path(p["source_root"]);tree=json.loads(pin(p["tree"]).read_text())
    need(tree["sha"]==p["tree_sha"] and not tree["truncated"],"exact tree")
    entries=[x for x in tree["tree"] if x["type"]=="blob" and x["path"].startswith("native/")]
    for x in entries:
        f=source/x["path"];b=os.readlink(f).encode() if x["mode"]=="120000" else f.read_bytes()
        need(hashlib.sha1(("blob %d"%len(b)).encode()+b"\0"+b).hexdigest()==x["sha"],"native source "+x["path"])
    alg=pin(p["algorithm"]);root=Path(p["output"]);need(not root.exists(),"exclusive result")
    root.mkdir(mode=0o700);build=root/"build"
    targets=("ip_session_real","ip_semantic_real","ip_cpu_physical_real")
    for name,cmd in (("configure",["cmake","-S",str(source/"native/tests/codec-av1"),"-B",str(build),"-DCMAKE_BUILD_TYPE=Release"]),("build",["cmake","--build",str(build),"--parallel","4","--target",*targets])):
        with (root/(name+".log")).open("x") as log:subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=180)
    reports={}
    for label,w,h in (("SD",640,384),("HD",1920,1080)):
        src=pin(p["inputs"][label]);need(src.stat().st_size>=w*h*3,"source extent")
        d=root/label;d.mkdir()
        rows={}
        for name,target,mode in (("session",targets[0],None),("semantic",targets[1],None),("split",targets[2],"split"),("combined",targets[2],"combined"),("fault",targets[2],"fault"),("fault-rd",targets[2],"fault-rd")):
            prefix=d/name
            cmd=["taskset","-c","15",str(build/target),str(alg),str(src),str(w),str(h),str(prefix)]+([mode] if mode else [])
            t=time.monotonic_ns()
            with (d/(name+".log")).open("x") as log:subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=60)
            rows[name]=dict(wall_ns=time.monotonic_ns()-t,lines=[json.loads(l) for l in (d/(name+".log")).read_text().splitlines() if l.startswith("{")])
            if name.startswith("fault"):
                need(rows[name]["lines"][-1]["no_partial_gop"] and rows[name]["lines"][-1]["quiescent"] and not list(d.glob(name+".ivf")),"fault retirement")
                continue
            for ext in (".ivf",".yuv"):
                need((d/(name+ext)).is_file(),"output")
                if name!="session":need(sha(d/(name+ext))==sha(d/("session"+ext)),"exact normative "+name+ext)
            if name!="session":
                for ext in (".ledger",".proposals",".tile"):
                    for slot,part in ((0,"-key"),(1,"")):
                        need(sha(d/(name+part+ext))==sha(d/("session-f"+str(slot)+ext)),"exact decision "+name+part+ext)
        for decoder in ("libdav1d","libaom-av1"):
            out=d/(decoder+".yuv")
            subprocess.run(["taskset","-c","15","ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v",decoder,"-i",str(d/"split.ivf"),"-pix_fmt","yuv420p","-f","rawvideo",str(out)],check=True,timeout=60)
            need(sha(out)==sha(d/"split.yuv"),"decoder exact");out.unlink()
        reports[label]=dict(runs=rows,ivf_sha256=sha(d/"split.ivf"),recon_sha256=sha(d/"split.yuv"),dual_decode_exact=True)
        print(json.dumps({label:reports[label]},sort_keys=True),flush=True)
    result=dict(status="ACTUAL_ORIGINAL_CPU_REGRESSION",source_blobs=len(entries),source_tree=p["tree_sha"],reports=reports,formal_authority=False,physical_cuda_dma=False)
    with (root/"report.json").open("x") as f:json.dump(result,f,sort_keys=True)
if __name__=="__main__":main(*sys.argv[1:])
