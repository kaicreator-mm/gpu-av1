#!/usr/bin/env python3
import argparse,json,pathlib,sys,subprocess
from unittest.mock import patch
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"g06f"/"integration"))
from smoke import rawframe,sha
import codec,check_wire
import inverse_scalar
sys.path[:0]=[str(HERE),str(HERE.parents[1]/"g06g"/"native")]
from backend import NativeCPU
import inter_ac
def need(x,m):
    if not x:raise AssertionError(m)
def frame(t):
    a=bytearray()
    for p,(w,h) in enumerate(((192,256),(96,128),(96,128))):
        for y in range(h):
            for x in range(w):
                v=45+(x//5*3+y//7*2+t*9+p*21)%120
                if t>=2:v=240-v
                a.append(v)
    return bytes(a)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--library",required=True,type=pathlib.Path)
    p.add_argument("--bin-dir",required=True,type=pathlib.Path)
    p.add_argument("--out-dir",required=True,type=pathlib.Path)
    a=p.parse_args();d=a.out_dir.resolve();d.mkdir(parents=True,exist_ok=True)
    n=NativeCPU(a.library);rows=[]
    cases=[("motion3",b"".join(rawframe(t,False) for t in range(3)),(0,)),
           ("fresh-reset4",b"".join(frame(t) for t in range(4)),(0,2)),
           ("flat2",bytes([128])*(2*73728),(0,)),
           ("chroma2",bytes([128])*73728+bytes([128])*(192*256)+bytes(64+(i//96)%64 for i in range(2*96*128)),(0,))]
    for name,raw,keys in cases:
        variants={}
        for mode in ("dc","ac"):
            v,y,l,_=codec.encode(raw,keys,native_cpu=n,inter_encoder=inter_ac.frame if mode=="ac" else None)
            dec,fs,limits=check_wire.parse(v,"inter-ac" if mode=="ac" else "mixed",inverse_scalar.inverse)
            need(dec==y,"actual parser pixels")
            for i,f in enumerate(fs):
                actual=[]
                for b in l["frames"][i]["blocks"]:
                    for z in b["planes"]:
                        q=[0]*1024
                        if f["type"] and mode=="dc":q[0]=z["q"]
                        else:
                            for pos,val in z["nonzero"]:q[pos]=val
                        actual.append(q)
                need(f.pop("coeffs")==actual,"coefficients")
                need(f["slots"]==l["frames"][i]["slots"] and f["generation"]==l["frames"][i]["generation"],"refs")
                if f["type"]:need(f["reference_sha256"]==sha(y[(i-1)*73728:i*73728]),"actual LAST")
            ivf=d/(name+"-"+mode+".ivf");ivf.write_bytes(v)
            for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o"],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(ivf),"-o"],"dav")]:
                dest=d/(name+"-"+mode+"."+suf)
                cmd=[str(a.bin_dir/exe)]+args+[str(dest)]+([str(ivf)] if exe=="aomdec" else [])
                subprocess.run(cmd,check=True,capture_output=True,timeout=20)
                need(dest.read_bytes()==y,"external decoder")
            sse=sum((x-z)**2 for x,z in zip(raw,y))
            interplanes=[p for f in l["frames"] if not f["key"] for b in f["blocks"] for p in b["planes"]]
            variants[mode]=dict(bytes=len(v),sse=sse,j=sse+1024*len(v),ivf_sha256=sha(v),recon_sha256=sha(y),frames=fs,limits=limits,
                inter_ac_y=sum(any(pos for pos,_ in p["nonzero"]) for p in interplanes if p["plane"]==0) if mode=="ac" else 0,
                inter_ac_uv=sum(any(pos for pos,_ in p["nonzero"]) for p in interplanes if p["plane"]!=0) if mode=="ac" else 0,
                inter_skip=sum(b["skip"] for f in l["frames"] if not f["key"] for b in f["blocks"]) if mode=="ac" else None,
                inter_luma_zero_chroma_nonzero=sum(not b["planes"][0]["nonzero"] and any(p["nonzero"] for p in b["planes"][1:]) for f in l["frames"] if not f["key"] for b in f["blocks"]) if mode=="ac" else None)
        row=dict(case=name,input_sha256=sha(raw),variants=variants);rows.append(row)
        print(json.dumps(dict(case=name,dc=variants["dc"]["j"],ac=variants["ac"]["j"],y=variants["ac"]["inter_ac_y"],uv=variants["ac"]["inter_ac_uv"],skip=variants["ac"]["inter_skip"],chroma_only=variants["ac"]["inter_luma_zero_chroma_nonzero"])),flush=True)
    need(any(r["variants"]["ac"]["inter_ac_y"] for r in rows) and any(r["variants"]["ac"]["inter_ac_uv"] for r in rows),"AC coverage")
    need(rows[2]["variants"]["ac"]["inter_skip"]==12 and rows[3]["variants"]["ac"]["inter_luma_zero_chroma_nonzero"]>0,"skip/chroma")
    # Fault at actual inter candidate path must not publish P frame or dispatch later.
    committed=[];old=codec.inter.ReferenceChain.publish
    def trace(self,i,k,y):
        committed.append(i);return old(self,i,k,y)
    original=n.candidates
    def fail(group):
        if group[0]["ordinal"]>=36:raise RuntimeError("injected inter candidate failure")
        return original(group)
    with patch.object(codec.inter.ReferenceChain,"publish",trace),patch.object(n,"candidates",fail):
        try:codec.encode(cases[0][1],(0,),native_cpu=n,inter_encoder=inter_ac.frame)
        except RuntimeError as e:need("injected inter" in str(e),"wrong failure")
        else:raise AssertionError("failure accepted")
    need(committed==[0],"failed reference published")
    report=dict(schema="gpu-av1-h02-wire-v1",rows=rows,failed_inter_commits=committed,library_sha256=sha(a.library.read_bytes()),
        scope="developer adapted parser, both pinned external decoders, fixed-profile identity GLOBALMV inter AC, no MV motion or new geometry")
    (d/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(dict(report=str(d/"report.json"),sha256=sha((d/"report.json").read_bytes()))))
if __name__=="__main__":main()
