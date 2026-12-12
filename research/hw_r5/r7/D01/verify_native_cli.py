#!/usr/bin/env python3
"""External CPU-only verification of native IP2 CLI; not encoder runtime."""
import hashlib,json,subprocess,sys,time
from pathlib import Path
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def main():
    root,cli,algorithm,source=map(Path,sys.argv[1:])
    root.mkdir(mode=0o700)
    w,h=1920,1080;cw,ch=640,384;x,y=640,320
    raw=root/"crop.yuv"
    with source.open("rb") as f,raw.open("xb") as out:
        for _ in range(4):
            frame=f.read(w*h*3//2);need(len(frame)==w*h*3//2,"source extent")
            off=0
            for div in (1,2,2):
                width,height=w//div,h//div
                for row in range(y//div,(y+ch)//div):
                    i=off+row*width+x//div
                    out.write(frame[i:i+cw//div])
                off+=width*height
    cmd=[str(cli),"encode-ip2",str(algorithm),str(raw),str(root/"out"),"4"]
    start=time.monotonic_ns();subprocess.run(cmd,check=True,timeout=120);elapsed=time.monotonic_ns()-start
    ivf=root/"out/encoded.ivf";recon=root/"out/recon.yuv"
    need(recon.stat().st_size==4*cw*ch*3//2,"internal recon extent")
    rsha=sha(recon);dec={}
    for name in ("libdav1d","libaom-av1"):
        out=root/(name+".yuv")
        subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-c:v",name,"-i",str(ivf),"-pix_fmt","yuv420p","-f","rawvideo",str(out)],check=True,timeout=30)
        need(sha(out)==rsha,"decoder "+name);dec[name]=sha(out)
    info=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0","-show_packets","-show_entries","packet=pts,flags","-of","json",str(ivf)],timeout=30))
    need([int(x["pts"]) for x in info["packets"]]==list(range(4)),"PTS")
    need([i for i,x in enumerate(info["packets"]) if "K" in x["flags"]]==[0,2],"key lineage")
    before=sha(ivf);need(subprocess.run(cmd,timeout=15).returncode!=0 and sha(ivf)==before,"existing output refusal")
    short=root/"short.yuv";short.write_bytes(b"x")
    need(subprocess.run([str(cli),"encode-ip2",str(algorithm),str(short),str(root/"bad"),"4"],timeout=15).returncode!=0 and not (root/"bad").exists(),"short source refusal")
    need(subprocess.run([str(cli),"encode-ip2",str(algorithm),str(raw),str(root/"unsupported"),"8"],timeout=15).returncode!=0 and not (root/"unsupported").exists(),"unsupported extent refusal")
    report=dict(frames=4,geometry=[cw,ch],gop=2,qindex=208,crop=[x,y,cw,ch],source_prefix_sha256=sha(raw),algorithm_sha256=sha(algorithm),cli_sha256=sha(cli),ivf_sha256=before,ivf_bytes=ivf.stat().st_size,recon_sha256=rsha,decoders=dec,elapsed_ns=elapsed,keys=[0,2],formal_authority=False)
    (root/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(report,sort_keys=True))
if __name__=="__main__":main()
