"""Bounded CPU diagnostic, external decode only; not native GPU qualification."""
import hashlib,json,subprocess,sys,time
from pathlib import Path
def sha(p):
    h=hashlib.sha256()
    with p.open("rb") as f:
        for b in iter(lambda:f.read(1<<20),b""):h.update(b)
    return h.hexdigest()
def need(ok,msg):
    if not ok:raise ValueError(msg)
def main():
    root,cli,alg,source=map(Path,sys.argv[1:])
    root.mkdir(mode=0o700)
    w,h,frames,gop=1920,1080,23,8
    n=w*h*3//2
    raw=root/"prefix.yuv"
    with source.open("rb") as src,raw.open("xb") as dst:
        for i in range(frames):
            b=src.read(n);need(len(b)==n,"source extent");dst.write(b)
    reports=[]
    for lanes in (1,3):
        out=root/("lane"+str(lanes))
        cmd=[str(cli),"encode-gop-stream",str(alg),str(raw),str(out),str(frames),str(w),str(h),str(lanes),str(gop)]
        start=time.monotonic_ns()
        log=subprocess.check_output(cmd,text=True,timeout=120)
        elapsed=time.monotonic_ns()-start;print(log,flush=True)
        need("peak_in_flight="+str(lanes) in log,"parallel work credit")
        ivf=out/"encoded.ivf";recon=out/"recon.yuv"
        need(recon.stat().st_size==frames*n,"recon extent")
        dec={}
        for name in ("libdav1d","libaom-av1"):
            yuv=out/(name+".yuv")
            subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-threads","2","-c:v",name,"-i",str(ivf),"-pix_fmt","yuv420p","-f","rawvideo",str(yuv)],check=True,timeout=45)
            dec[name]=sha(yuv);need(dec[name]==sha(recon),"decoder parity")
            yuv.unlink()
        info=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-show_packets","-show_entries","packet=pts,flags","-of","json",str(ivf)],timeout=20))
        need([int(x["pts"]) for x in info["packets"]]==list(range(frames)),"PTS")
        need([i for i,x in enumerate(info["packets"]) if "K" in x["flags"]]==list(range(0,frames,gop)),"key lineage")
        reports.append(dict(lanes=lanes,elapsed_ns=elapsed,fps=frames*1e9/elapsed,ivf=sha(ivf),recon=sha(recon),bytes=ivf.stat().st_size,decoders=dec))
    need(all(reports[0][k]==reports[1][k] for k in ("ivf","recon","bytes")),"parallel output drift")
    need(subprocess.run(cmd,timeout=10).returncode!=0 and sha(ivf)==reports[1]["ivf"],"no overwrite")
    for delta in ((str(frames-1),str(w),str(h),"3",str(gop)),(str(frames),str(w),str(h),"4",str(gop)),(str(frames),str(w),str(h),"3","121")):
        bad=root/"bad"
        need(subprocess.run([str(cli),"encode-gop-stream",str(alg),str(raw),str(bad),*delta],timeout=10).returncode!=0 and not bad.exists(),"invalid scope")
    result=dict(frames=frames,geometry=[w,h],qindex=208,gop=gop,source_sha256=sha(raw),algorithm_sha256=sha(alg),binary_sha256=sha(cli),reports=reports,ratio=reports[0]["elapsed_ns"]/reports[1]["elapsed_ns"],formal_authority=False,scope="rolling previous-reconstruction GLOBALMV native CPU diagnostic; no physical GPU or full GOP120 qualification")
    (root/"report.json").write_text(json.dumps(result,sort_keys=True)+"\n");print(json.dumps(result,sort_keys=True),flush=True)
if __name__=="__main__":main()
