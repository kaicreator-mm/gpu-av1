"""Two-source native GOP quality screen on owner-supplied nonholdout inputs.
Not a full-motion comparison, F02 qualification, or physical GPU run.
No re-encode of a retained baseline, no unbounded search.
"""
import argparse,hashlib,json,math,struct,subprocess,time
from pathlib import Path
import numpy as np
from pareto import aligned_tail,need
W,H,N=1920,1080,120
Y=W*H;BYTES=Y*3//2
def sha(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def pin(ref):
    p=Path(ref["path"]);need(p.is_absolute() and p.resolve()==p and sha(p)==ref["sha256"],"pin "+str(p));return p
def ivf_payload(p,frames=N):
    with p.open("rb") as f:
        header=f.read(32)
        need(len(header)==32 and header[:4]==b"DKIF" and header[8:12]==b"AV01","IVF")
        need(struct.unpack_from("<HH",header,12)==(W,H) and struct.unpack_from("<III",header,16)==(30,1,frames),"geometry/rate/extent")
        total=0
        for i in range(frames):
            h=f.read(12);need(len(h)==12,"packet header")
            n,pts=struct.unpack("<IQ",h);need(0<n<=50000 and pts==i,"packet order")
            need(len(f.read(n))==n,"packet data");total+=n
        need(not f.read(1),"IVF trailing bytes")
    return total
def psnr(sse,n):
    return None if sse==0 else 10*math.log10(255**2*n/sse)
def quality(src,recon,frames=N):
    need(src.stat().st_size==recon.stat().st_size==frames*BYTES,"raw extent")
    sums=[0,0,0];tails=[];counts=[Y,Y//4,Y//4]
    with src.open("rb") as a,recon.open("rb") as b:
        for i in range(frames):
            x=np.frombuffer(a.read(BYTES),dtype=np.uint8)
            y=np.frombuffer(b.read(BYTES),dtype=np.uint8)
            need(x.size==y.size==BYTES,"frame extent")
            d=x.astype(np.int16)-y.astype(np.int16)
            offset=0;frame=[]
            for j,n in enumerate(counts):
                v=d[offset:offset+n].astype(np.int32)
                s=int(np.sum(v*v,dtype=np.int64));sums[j]+=s;frame.append(s);offset+=n
            tails.append(psnr(frame[0],Y))
    return dict(y_psnr=psnr(sums[0],frames*Y),u_psnr=psnr(sums[1],frames*Y//4),
                v_psnr=psnr(sums[2],frames*Y//4),y_sse=sums[0],frame_y_psnr=tails)
def measure(src,folder,gop,seconds,scope,decode_dir,frames=N):
    ivf=folder/"encoded.ivf";recon=folder/"recon.yuv"
    payload=ivf_payload(ivf,frames)
    q=quality(src,recon,frames);need(q["y_psnr"] is not None,"finite source PSNR")
    # Independently decode existing bitstream; no new encoder invocation.
    for decoder in ("libdav1d","libaom-av1"):
        target=decode_dir/(decoder+".yuv")
        subprocess.run(["ffmpeg","-nostdin","-v","error","-xerror","-threads","1","-c:v",decoder,"-i",str(ivf),
            "-pix_fmt","yuv420p","-f","rawvideo",str(target)],check=True,timeout=90)
        need(sha(target)==sha(recon),"decode exact");target.unlink()
    packets=json.loads(subprocess.check_output(["ffprobe","-v","error","-select_streams","v:0",
        "-show_packets","-show_entries","packet=pts,flags","-of","json",str(ivf)],text=True))["packets"]
    need([int(p["pts"]) for p in packets]==list(range(frames)),"decoder packet order")
    need([int(p["pts"]) for p in packets if "K" in p["flags"]]==list(range(0,frames,gop)),"closed GOP key extent")
    return dict(scope=scope,gop=gop,frames=frames,ivf_sha256=sha(ivf),recon_sha256=sha(recon),
                payload_bytes=payload,bitrate_kbps=payload*8*30/frames/1000,service_seconds=seconds,
                service_fps=frames/seconds,dual_decode_exact=True,**q)
def main(a):
    p=json.loads(pin(dict(path=a.plan,sha256=a.pin)).read_text())
    need(p["schema"]=="r8.f02.native-gop-screen.v1" and p["frames"]==N and p["gops"]==[2,40] and p["lanes"]==3 and not p["formal54"],"scope")
    need(pin(p["runner"])==Path(__file__).resolve(),"runner")
    exe=pin(p["binary"]);alg=pin(p["algorithm"]);root=Path(p["output"])
    need(not root.exists(),"no replay");root.mkdir(mode=0o700)
    reports={}
    for name in ("BBB","Bigora"):
        ref=p["sources"][name];src=pin(ref["prefix"]);original=pin(ref["original"])
        need(src.stat().st_size==N*BYTES,"source extent")
        with original.open("rb") as f:need(hashlib.sha256(f.read(N*BYTES)).hexdigest()==ref["prefix"]["sha256"],"source prefix")
        d=root/name;d.mkdir()
        rows={}
        for gop in (2,40):
            retained=name=="BBB" and gop==2
            if retained:
                r=p["retained"];folder=Path(r["folder"])
                need(pin(r["ivf"])==folder/"encoded.ivf" and pin(r["recon"])==folder/"recon.yuv","retained output")
                timing=pin(r["timing"]).read_text();seconds=float(timing.split()[0].split("=")[1])
                scope="retained CPU declared-refill GOP2; not a contemporaneous matched comparison"
            else:
                folder=d/str(gop);cmd=[str(exe),"encode-gop-refill-stream",str(alg),str(src),str(folder),str(N),str(W),str(H),"3",str(gop)]
                t=time.monotonic_ns()
                with (d/(str(gop)+".log")).open("x") as log:subprocess.run(cmd,stdout=log,stderr=subprocess.STDOUT,check=True,timeout=120)
                seconds=(time.monotonic_ns()-t)/1e9;scope="actual CPU native GOP-refill, same fixed GLOBALMV Q208"
            row=measure(src,folder,gop,seconds,scope,d);rows[str(gop)]=row
            with (d/(str(gop)+".json")).open("x") as f:json.dump(row,f,sort_keys=True,allow_nan=False)
        b,c=rows["2"],rows["40"]
        tail=aligned_tail(b["frame_y_psnr"],c["frame_y_psnr"],N)
        reports[name]=dict(source_sha256=ref["prefix"]["sha256"],baseline={k:v for k,v in b.items() if k!="frame_y_psnr"},
            candidate={k:v for k,v in c.items() if k!="frame_y_psnr"},loss_db=b["y_psnr"]-c["y_psnr"],
            bytes_ratio=c["payload_bytes"]/b["payload_bytes"],service_ratio=c["service_fps"]/b["service_fps"],tail=tail,
            quality_limits_met=b["y_psnr"]-c["y_psnr"]<=.5 and c["payload_bytes"]<=1.05*b["payload_bytes"] and tail["pass_tail"])
        print(json.dumps({name:reports[name]},sort_keys=True,allow_nan=False),flush=True)
    r=dict(status="ACTUAL_NATIVE_CPU_GOP_QUALITY_SCREEN",reports=reports,
           formal_authority=False,physical_qualification=False,default_promotion=False,
           qualification="HOLD: CPU strategy screen only; BBB baseline historical, no matched GPU or steady-state timing")
    with (root/"report.json").open("x") as f:json.dump(r,f,sort_keys=True,allow_nan=False)
if __name__=="__main__":
    ap=argparse.ArgumentParser();ap.add_argument("--plan",required=True);ap.add_argument("--pin",required=True);main(ap.parse_args())
