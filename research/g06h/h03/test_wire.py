#!/usr/bin/env python3
"""Actual nonzero NEWMV closed-loop wire and identity AC comparator."""
import argparse,pathlib,sys,json,subprocess,base64,hashlib
from unittest.mock import patch
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"g06f"/"integration"))
import codec,check_wire,inverse_scalar
sys.path[:0]=[str(HERE),str(HERE.parent/"h02"),str(HERE.parents[1]/"g06g"/"native"),str(HERE.parents[1]/"g06f"/"integration")]
from backend import NativeCPU
from smoke import rawframe
import motion_wire,inter_ac

def ck(x,m):
    if not x:raise AssertionError(m)
def sha(x):return hashlib.sha256(x).hexdigest()
def translated(ref,dx,dy):
    out=bytearray()
    for p,(w,h,off) in enumerate(((192,256,0),(96,128,49152),(96,128,61440))):
        s=1 if p==0 else 2
        for y in range(h):
            yy=max(0,min(h-1,y+dy//s))
            for x in range(w):
                xx=max(0,min(w-1,x+dx//s))
                out.append(ref[off+yy*w+xx])
    return bytes(out)
def fresh(t):
    return bytes(32+(x//9*21+y//7*15+p*27+t*3)%180
        for p,(w,h) in enumerate(((192,256),(96,128),(96,128))) for y in range(h) for x in range(w))
def main():
    p=argparse.ArgumentParser();p.add_argument("--native",type=pathlib.Path,required=True)
    p.add_argument("--motion",type=pathlib.Path,required=True);p.add_argument("--bin-dir",type=pathlib.Path,required=True)
    p.add_argument("--out-dir",type=pathlib.Path,required=True);a=p.parse_args()
    d=a.out_dir.resolve();d.mkdir(parents=True,exist_ok=False);n=NativeCPU(a.native);m=motion_wire.MotionEncoder(a.motion)
    # Generate a moving input from a textured source, not a forced emitted MV.
    src=fresh(0);first=codec.ac.encode_frame(src,0,native=n)[1]
    moving=src+translated(first,6,-4)+translated(first,-8,6)
    reset=moving[:2*73728]+fresh(3)+translated(fresh(3),-6,4)
    rows=[];streams=[]
    for name,raw,keys in [("translation3",moving,(0,)),("reset4",reset,(0,2)),("motion3",b"".join(rawframe(t,False) for t in range(3)),(0,))]:
        variants={}
        for mode,encoder in (("identity",inter_ac.frame),("motion",m.frame)):
            v,y,l,_=codec.encode(raw,keys,native_cpu=n,inter_encoder=encoder)
            dec,fs,lim=check_wire.parse(v,"motion" if mode=="motion" else "inter-ac",inverse_scalar.inverse)
            ck(dec==y,"actual parsed pixels")
            count=0;joint0=0
            for i,f in enumerate(fs):
                b=l["frames"][i]["blocks"];actual=[]
                for block in b:
                    for pl in block["planes"]:
                        q=[0]*1024
                        for pos,val in pl["nonzero"]:q[pos]=val
                        actual.append(q)
                ck(f.pop("coeffs")==actual,"coeff vectors")
                ck(f["slots"]==l["frames"][i]["slots"] and f["generation"]==l["frames"][i]["generation"],"reference state")
                if f["type"]:
                    ck(f["reference_sha256"]==sha(y[(i-1)*73728:i*73728]),"actual LAST")
                    if mode=="motion":
                        for r,block in zip(f["stats"]["motion"],b):
                            ck(all(r[k]==block[k] for k in r),"actual parsed MV")
                            count+=r["mode"]=="NEWMV"
                            joint0+=r["mode"]=="NEWMV" and r["mv"]==r["pred_mv"]
            f=d/(name+"-"+mode+".ivf");f.write_bytes(v)
            for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
                proc=subprocess.run([str(a.bin_dir/exe)]+args,capture_output=True,timeout=25)
                ck(proc.returncode==0,(exe,proc.stderr.decode(errors="replace")))
                ck(pathlib.Path(str(f)+"."+suf).read_bytes()==y,("external decoder pixel mismatch",name,mode,exe))
            sse=sum((x-z)**2 for x,z in zip(raw,y))
            variants[mode]=dict(bytes=len(v),sse=sse,j=sse+1024*len(v),ivf_sha256=sha(v),recon_sha256=sha(y),
                frames=fs,limits=lim,nonzero_mv=count,joint0=joint0)
            streams.append(dict(name=f.name,bytes=len(v),sha256=sha(v),ivf_base64=base64.b64encode(v).decode()))
        print(json.dumps(dict(case=name,identity=variants["identity"]["j"],motion=variants["motion"]["j"],nonzero=variants["motion"]["nonzero_mv"],joint0=variants["motion"]["joint0"])),flush=True)
        rows.append(dict(case=name,input_sha256=sha(raw),variants=variants))
    ck(rows[0]["variants"]["motion"]["nonzero_mv"]>0,"no actual NEWMV emitted")
    report=dict(schema="gpu-av1-h03-actual-wire-v1",rows=rows,native_sha256=sha(a.native.read_bytes()),motion_sha256=sha(a.motion.read_bytes()),scope="actual bounded CPU motion wire, developer parser shares normative stack model; dual external decoders; no GPU codec speed claim")
    (d/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    (d/"actual-wire.json").write_text(json.dumps(dict(streams=streams),separators=(",",":"))+"\n")
    print("REPORT",sha((d/"report.json").read_bytes()))
if __name__=="__main__":main()
