#!/usr/bin/env python3
"""Actual larger motion wire plus old profile regression; CPU only."""
import argparse,pathlib,sys,json,subprocess,hashlib,base64
HERE=pathlib.Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/"h04"),str(HERE)]
import codec640 as h
import codec,check_wire,inverse_scalar
from backend import NativeCPU
from motion_wire import MotionEncoder
def sha(b):return hashlib.sha256(b).hexdigest()
def ck(x,m):
    if not x:raise AssertionError(m)
def texture(w,h):
    return bytes(40+(x//13*11+y//11*17+p*23)%160 for p in range(3)
        for y in range(h//(2 if p else 1)) for x in range(w//(2 if p else 1)))
def shift(ref,w,h,dx,dy):
    out=bytearray();off=0
    for p in range(3):
        s=2 if p else 1;pw,ph=w//s,h//s
        for y in range(ph):
            for x in range(pw):
                xx=max(0,min(pw-1,x+dx//s));yy=max(0,min(ph-1,y+dy//s))
                out.append(ref[off+yy*pw+xx])
        off+=pw*ph
    return bytes(out)
def main():
    p=argparse.ArgumentParser()
    for arg in ("native","motion","bin-dir","out-dir"):p.add_argument("--"+arg,type=pathlib.Path,required=True)
    a=p.parse_args();d=a.out_dir;d.mkdir(parents=True,exist_ok=False)
    m=MotionEncoder(a.motion);n=NativeCPU(a.native,h.GEOMETRY)
    small=NativeCPU(a.native)
    sys.path.insert(0,str(HERE.parents[1]/"g06f"/"integration"))
    from smoke import rawframe
    v,y,_,_=codec.encode(b"".join(rawframe(t,False) for t in range(3)),(0,),native_cpu=small,inter_encoder=m.frame)
    ck(sha(v)=="72688a760077bb98e28e0101b1ecd0b0e8b99bb62934b1f8a524e78a115305df" and sha(y)=="6c829d40c92f419c7fd0fcf0d67795ecaf6812461bf30ca8b71d957a5dac8a39","small motion regression")
    regression=dict(ivf=sha(v),recon=sha(y))
    raw=texture(640,384);ref=codec.ac.encode_frame(raw,0,n,h.GEOMETRY)[1]
    src=raw+shift(ref,640,384,6,-4)+shift(ref,640,384,-8,6)
    rows=[];streams=[]
    for name,input,keys in [("translation3",src,(0,)),("reset4",src[:2*h.FRAME]+raw+shift(ref,640,384,-6,4),(0,2))]:
        variants={}
        for mode in ("identity","motion"):
            v,y,l=h.encode(input,keys,n,inter_encoder=m.frame if mode=="motion" else None)
            rec,fs,limits=check_wire.parse(v,"motion" if mode=="motion" else "inter-ac",inverse_scalar.inverse,h.GEOMETRY)
            ck(rec==y,"parser reconstruction")
            count=joint0=0
            for i,f in enumerate(fs):
                blocks=l["frames"][i]["blocks"];expected=[]
                ck(len(blocks)==60,"block count")
                for b in blocks:
                    for pl in b["planes"]:
                        q=[0]*1024
                        for pos,val in pl["nonzero"]:q[pos]=val
                        expected.append(q)
                ck(f.pop("coeffs")==expected,"actual coefficient vectors")
                ck(f["slots"]==l["frames"][i]["slots"] and f["generation"]==l["frames"][i]["generation"],"reference state")
                if f["type"]:
                    ck(f["reference_sha256"]==sha(y[(i-1)*h.FRAME:i*h.FRAME]),"actual LAST")
                    if mode=="motion":
                        for r,b in zip(f["stats"]["motion"],blocks):
                            ck(all(r[k]==b[k] for k in r),"actual motion")
                            count+=r["mode"]=="NEWMV";joint0+=r["mode"]=="NEWMV" and r["mv"]==r["pred_mv"]
            f=d/(name+"-"+mode+".ivf");f.write_bytes(v)
            for exe,args,suffix in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
                proc=subprocess.run([str(a.bin_dir/exe)]+args,capture_output=True,timeout=30)
                ck(proc.returncode==0,(exe,proc.stderr.decode(errors="replace")))
                ck(pathlib.Path(str(f)+"."+suffix).read_bytes()==y,("dual decoder",mode,exe))
            sse=sum((a-b)**2 for a,b in zip(input,y))
            variants[mode]=dict(bytes=len(v),sse=sse,j=sse+1024*len(v),ivf_sha256=sha(v),recon_sha256=sha(y),
                nonzero_mv=count,joint0=joint0,frames=fs,limits=limits)
            streams.append(dict(name=f.name,bytes=len(v),sha256=sha(v),ivf_base64=base64.b64encode(v).decode()))
        ck(variants["motion"]["nonzero_mv"]>0,"no motion")
        print(json.dumps(dict(case=name,**{k:{z:v[z] for z in ("bytes","sse","j","nonzero_mv","joint0")} for k,v in variants.items()})),flush=True)
        rows.append(dict(case=name,input_sha256=sha(input),variants=variants))
    report=dict(schema="gpu-av1-motion640-v1",rows=rows,regression=regression,native_sha256=sha(a.native.read_bytes()),motion_sha256=sha(a.motion.read_bytes()),scope="actual fixed640 Level2.1 CPU motion wire, developer parser and pinned dual decoder, no GPU")
    (d/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    (d/"actual-wire.json").write_text(json.dumps(dict(streams=streams),separators=(",",":"))+"\n")
    print("REPORT",sha((d/"report.json").read_bytes()))
if __name__=="__main__":main()
