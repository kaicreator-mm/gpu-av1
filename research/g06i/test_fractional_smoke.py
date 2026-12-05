"""Small CPU-only combined-path development smoke, not a GPU benchmark."""
import argparse,json,subprocess
from pathlib import Path
from encode_cli import build,execute,NativeCPU,sha,need
import adaptive_partition as ap
import check_wire
G=(640,384)
def fixture(native):
    w,h=G
    raw=bytes(40+((x//32+y//32)%2)*140 if (x//64+y//64)%2 else 55+(x*3+y*5)%120 for y in range(h) for x in range(w))
    raw+=bytes(65+(x*3+y*7+p*23)%126 for p in (0,1) for y in range(h//2) for x in range(w//2))
    _,ref,_=ap.encode_frame(raw,0,native,G)
    shifted=bytearray(len(ref))
    for by in range(h//64):
        for bx in range(w//64):
            mv=(4 if by<h//64-1 else -4,4 if bx<w//64-1 else -4)
            for p,n in enumerate((64,32,32)):
                pw=w if not p else w//2
                off=(0,w*h,w*h*5//4)[p]
                pred=native.predict_subpel(ref,G,p,bx,by,mv)
                for j in range(n):
                    pos=off+(by*n+j)*pw+bx*n
                    shifted[pos:pos+n]=bytes(pred[j*n:(j+1)*n])
    return raw+bytes(shifted)
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--bin-dir",type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    lib,motion,_=build(a.out/"build");native=NativeCPU(lib,G,max_frames=8,qindex=160)
    raw=fixture(native)
    v,y,l,m=execute(raw,(0,),native,motion,adaptive=True,half=True)
    f=a.out/"combined.ivf";f.write_bytes(v)
    splits=sum(b["split"] for b in l["frames"][0]["blocks"])
    frac=sum(any(x%16 for x in b["mv"]) for b in l["frames"][1]["blocks"])
    need(splits>0 and frac>0,"actual split/fractional feature coverage")
    decoded,fs,limits=check_wire.parse(v,"motion",lambda b:native.candidates([b])[0],G,max_frames=8,qindex=160,half=True,adaptive=True)
    need(decoded==y,"developer parser pixels")
    print("CPU WIRE",len(v),"split",splits,"fractional",frac,flush=True)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(a.bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        rec=Path(str(f)+"."+suf).read_bytes()
        if rec!=y:print("MISMATCH",exe,len(rec),len(y),next((i for i,(x,z) in enumerate(zip(rec,y)) if x!=z),None),flush=True)
        need(rec==y,"external decoder "+exe)
    report=dict(scope="one CPU synthetic combined development smoke, no GPU run",geometry=G,qindex=160,
        split_sbs=splits,fractional_blocks=frac,bytes=len(v),ivf_sha256=sha(v),recon_sha256=sha(y),dual_decoder_exact=True)
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("REPORT",json.dumps(report),flush=True)
if __name__=="__main__":main()
