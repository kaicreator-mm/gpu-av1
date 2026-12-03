#!/usr/bin/env python3
"""Actual aligned HD and eight-frame continuous codec tests, external decoders."""
import argparse,hashlib,json,pathlib,subprocess,sys,time
from codec_aligned import encode,NativeCPU,MotionEncoder,codec,PROFILES
import check_wire
def sha(b):return hashlib.sha256(b).hexdigest()
def need(x,m):
    if not x:raise AssertionError(m)
def texture(w,h,t):
    # Smooth, spatially varying, deterministic translation, no decoder-derived input.
    out=bytearray()
    for p in range(3):
        s=2 if p else 1;pw,ph=w//s,h//s
        for y in range(ph):
            yy=max(0,min(ph-1,y-2*t//s))
            out.extend(45+((max(0,min(pw-1,x+4*t//s))//17*3+yy//19*4+p*21)%125) for x in range(pw))
    return bytes(out)
def main():
    p=argparse.ArgumentParser()
    for key in ("native","motion","bin-dir","out-dir"):p.add_argument("--"+key,type=pathlib.Path,required=True)
    p.add_argument("--case",choices=("hd","continuous"),required=True);a=p.parse_args()
    geom,keys,n=((1920,1088),(0,),2) if a.case=="hd" else ((640,384),(0,4),8)
    w,h=geom;frame=w*h*3//2
    d=a.out_dir;d.mkdir(parents=True,exist_ok=False)
    native=NativeCPU(a.native,geom,max_frames=PROFILES[geom][3])
    m=MotionEncoder(a.motion)
    raw=b"".join(texture(w,h,i) for i in range(n))
    t=time.perf_counter();v,y,l=encode(raw,keys,native,m);wall=(time.perf_counter()-t)*1000
    print("ENCODED",a.case,len(v),wall,flush=True)
    f=d/(a.case+".ivf");f.write_bytes(v)
    # Actual byte parser uses existing exact native inverse (same arithmetic as
    # encoder); independent external decoders verify every output pixel.
    rec,fs,limits=check_wire.parse(v,"motion",lambda b:native.candidates([b])[0],geom,max_frames=PROFILES[geom][3])
    need(rec==y,"parsed reconstruction")
    count=joint0=0;frames=[]
    for i,fr in enumerate(fs):
        led=l["frames"][i];blocks=led["blocks"];expected=[]
        for b in blocks:
            for pl in b["planes"]:
                q=[0]*1024
                for pos,val in pl["nonzero"]:q[pos]=val
                expected.append(q)
        need(fr.pop("coeffs")==expected,"actual coefficients")
        need(fr["slots"]==led["slots"] and fr["generation"]==led["generation"],"actual references")
        if fr["type"]:
            need(fr["reference_sha256"]==sha(y[(i-1)*frame:i*frame]),"LAST")
            for r,b in zip(fr["stats"]["motion"],blocks):
                need(all(r[k]==b[k] for k in r),"actual MV")
                count+=r["mode"]=="NEWMV";joint0+=r["mode"]=="NEWMV" and r["mv"]==r["pred_mv"]
            fr["stats"].pop("motion")
        frames.append(fr)
    need(count>0,"no actual motion")
    need(all(limits[k]==l["level"][k] for k in limits),"actual level ledger")
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(a.bin_dir/exe)]+args,capture_output=True,timeout=40)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        need(pathlib.Path(str(f)+"."+suf).read_bytes()==y,("decoder pixels",exe))
    report=dict(schema="gpu-av1-aligned-v1",case=a.case,geometry=geom,frames=frames,frame_count=n,
        nonzero_mv=count,joint0=joint0,bytes=len(v),wall_ms=wall,input_sha256=sha(raw),ivf_sha256=sha(v),
        recon_sha256=sha(y),limits=limits,dual_decoder_exact=True,native_sha256=sha(a.native.read_bytes()),
        motion_sha256=sha(a.motion.read_bytes()),search=m.search_metrics,
        scope="CPU-only synthetic fixed Q128 aligned full SB64; 1920x1088 coded and displayed, not cropped1080; no production throughput")
    (d/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("REPORT",json.dumps({k:report[k] for k in ("case","geometry","frame_count","nonzero_mv","joint0","bytes","wall_ms","ivf_sha256","recon_sha256","limits","dual_decoder_exact")}),flush=True)
if __name__=="__main__":main()
