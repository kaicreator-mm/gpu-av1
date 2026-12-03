#!/usr/bin/env python3
"""H04 fresh actual bitstreams and focused controls. Developer evidence."""
import argparse,pathlib,sys,subprocess,json,hashlib,base64
from unittest.mock import patch
import codec640 as h
import codec,check_wire,inverse_scalar
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[2]/"g06f"/"integration"))
from smoke import rawframe
from backend import NativeCPU
def need(x,m):
    if not x:raise AssertionError(m)
def sha(b):return hashlib.sha256(b).hexdigest()
def frame(t):
    data=bytearray()
    for p,(w,hh) in enumerate(((640,384),(320,192),(320,192))):
        for y in range(hh):
            for x in range(w):
                v=32+(x//7*3+y//9*2+p*23+t*5)%170
                if t>=2:v=255-v
                data.append(v)
    return bytes(data)
def flat_chroma():
    flat=bytes([128])*h.FRAME
    changed=bytes([128])*(640*384)+bytes(64+(i//320)%64 for i in range(2*320*192))
    return flat+flat+changed
def main():
    p=argparse.ArgumentParser();p.add_argument("--library",type=pathlib.Path,required=True)
    p.add_argument("--bin-dir",type=pathlib.Path,required=True);p.add_argument("--out-dir",type=pathlib.Path,required=True)
    a=p.parse_args();d=a.out_dir.resolve();d.mkdir(parents=True,exist_ok=False)
    n=NativeCPU(a.library,h.GEOMETRY);old=NativeCPU(a.library)
    # Accepted H02 192x256 motion3 hash unchanged after explicit geometry refactor.
    raw=b"".join(rawframe(t,False) for t in range(3))
    v,y,l,_=codec.encode(raw,(0,),native_cpu=old,inter_encoder=h.inter_ac.frame)
    need(sha(v)=="b2960f0114ad0d6f6e878d65d31b4db8549e68ca6808df7156cfd6f4d66f7c7c" and sha(y)=="bd9ef821097d5faea7f1f4510188d96d6dcfe9e976c21f7259b7f1089dfc9cca","old regression")
    regression=dict(ivf_sha256=sha(v),recon_sha256=sha(y))
    rows=[];streams=[]
    for name,raw,keys in [("reset4",b"".join(frame(t) for t in range(4)),(0,2)),("flat-chroma3",flat_chroma(),(0,))]:
        v,y,l=h.encode(raw,keys,n)
        dec,fs,lim=check_wire.parse(v,"inter-ac",inverse_scalar.inverse,h.GEOMETRY)
        need(dec==y,"actual parsed recon")
        counts=dict(ac_y=0,ac_uv=0,skip=0,chroma_only=0)
        for i,f in enumerate(fs):
            vec=f.pop("coeffs");expected=[];frame_info=l["frames"][i]
            need(len(frame_info["blocks"])==60 and len(vec)==180,"geometry")
            for b in frame_info["blocks"]:
                group=[]
                for p in b["planes"]:
                    q=[0]*1024
                    for pos,val in p["nonzero"]:q[pos]=val
                    expected.append(q);group.append(q)
                if f["type"]:
                    counts["ac_y"]+=any(group[0][1:])
                    counts["ac_uv"]+=sum(any(q[1:]) for q in group[1:])
                    counts["skip"]+=not any(any(q) for q in group)
                    counts["chroma_only"]+=not any(group[0]) and any(any(q) for q in group[1:])
            need(vec==expected,"actual coefficient vectors")
            need(f["slots"]==frame_info["slots"] and f["generation"]==frame_info["generation"],"references")
            t=l["level"]["frames"][i]
            for k in ("arrival","removal","presentation","packet_bytes","slots"):need(f[k]==t[k],"actual timing "+k)
            if f["type"]:need(f["reference_sha256"]==sha(y[(i-1)*h.FRAME:i*h.FRAME]),"actual LAST")
        need(lim["peak_pool"]==l["level"]["peak_pool"] and lim["peak_buffer_bits"]==l["level"]["peak_buffer_bits"],"pool/buffer")
        f=d/(name+".ivf");f.write_bytes(v)
        for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
            subprocess.run([str(a.bin_dir/exe)]+args,check=True,capture_output=True,timeout=30)
            need(pathlib.Path(str(f)+"."+suf).read_bytes()==y,"dual decoder")
        row=dict(case=name,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),bytes=len(v),
            sse=sum((x-z)**2 for x,z in zip(raw,y)),frames=fs,limits=lim,coverage=counts,dual_decoder_exact=True)
        rows.append(row);streams.append(dict(name=f.name,bytes=len(v),sha256=sha(v),ivf_base64=base64.b64encode(v).decode()))
        print(json.dumps(row),flush=True)
    need(rows[0]["coverage"]["ac_y"]>0 and rows[0]["coverage"]["ac_uv"]>0,"AC coverage")
    need(rows[1]["coverage"]["skip"]==60 and rows[1]["coverage"]["chroma_only"]==60,"skip/chroma coverage")
    # Oversize packet injected AFTER actual frame reconstruction, before reference commit.
    committed=[];orig=h.codec.inter.ReferenceChain.publish;real=h.inter_ac.frame
    def trace(self,i,k,y):
        committed.append(i);return orig(self,i,k,y)
    def oversized(*args):
        tile,y,l=real(*args)
        return h.codec.prior.obu(4,bytes(12500)),y,l
    with patch.object(h.codec.inter.ReferenceChain,"publish",trace),patch.object(h.inter_ac,"frame",oversized):
        try:h.encode(flat_chroma(),(0,),n)
        except ValueError as e:need("packet cap" in str(e),"wrong error")
        else:raise AssertionError("oversize accepted")
    need(committed==[0],"oversize reference published")
    report=dict(schema="gpu-av1-h04-wire-v1",rows=rows,regression=regression,oversize_commits=committed,
        library_sha256=sha(a.library.read_bytes()),scope="developer geometry-aware parser, pinned dual decoder, CPU-only restricted Level2.1 identity AC inter")
    (d/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    (d/"actual-wire.json").write_text(json.dumps(dict(streams=streams),separators=(",",":"))+"\n")
    print(json.dumps(dict(report=str(d/"report.json"),sha256=sha((d/"report.json").read_bytes()))))
if __name__=="__main__":main()
