#!/usr/bin/env python3
"""Developer held-out synthetic check, not independent Oracle.
Freeze candidate source and lambda before generating these separate inputs.
"""
import argparse, hashlib, json, math, pathlib, subprocess
import ac_wire as ac
import dc_wire as dc

def sha(b): return hashlib.sha256(b).hexdigest()

def input_clip(kind):
    result=bytearray()
    for t in range(2):
        for p in range(3):
            w,h=(192,256) if p==0 else (96,128)
            for y in range(h):
                for x in range(w):
                    if kind=="smooth-motion":
                        val=105+int(36*math.sin((x+5*t+19*p)/27)+24*math.cos((y-3*t+11*p)/31))
                    elif kind=="edges":
                        val=35+150*int(((x+8*t)//29+(y//41)+p)%2==0)
                    elif kind=="dark-grain":
                        # Integer hash, independent of the D02 training generator.
                        v=((x+1)*73856093 ^ (y+1)*19349663 ^ (t+7)*83492791 ^ (p+3)*2654435761)&0xffffffff
                        v^=v>>16;v=(v*2246822519)&0xffffffff;v^=v>>13
                        val=(28 if p==0 else 116)+v%47
                    elif kind=="flat":
                        val=(92,144,110)[p]+t*2
                    else: raise ValueError(kind)
                    result.append(max(0,min(255,val)))
    return bytes(result)

def sse_planes(raw,recon):
    s=[0,0,0]; start=0
    for _ in range(2):
        for p,n in enumerate((192*256,96*128,96*128)):
            s[p]+=sum((a-b)**2 for a,b in zip(raw[start:start+n],recon[start:start+n]))
            start+=n
    return s

def measure(raw,ivf,recon):
    assert len(raw)==len(recon)==147456
    s=sse_planes(raw,recon); n=(2*192*256,2*96*128,2*96*128)
    return dict(bytes=len(ivf),ivf_sha256=sha(ivf),recon_sha256=sha(recon),sse=s,
                psnr=[None if x==0 else 10*math.log10(255**2*m/x) for x,m in zip(s,n)],
                cost=sum(s)+128*8*len(ivf))

def check_decode(b,d,name,ivf,recon):
    v=d/(name+".ivf");v.write_bytes(ivf)
    a=d/(name+".aom.yuv");z=d/(name+".dav.yuv")
    for cmd in ([b/"aomdec","--i420","--rawvideo","--threads=1","-o",a,v],
                [b/"dav1d","-q","--threads","1","--strict","1","--muxer","yuv","-i",v,"-o",z]):
        subprocess.run(list(map(str,cmd)),check=True,capture_output=True,timeout=20)
    if a.read_bytes()!=recon or z.read_bytes()!=recon: raise ValueError(name+" decoder mismatch")

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--bin-dir",type=pathlib.Path,required=True)
    p.add_argument("--out-dir",type=pathlib.Path,required=True)
    a=p.parse_args(); d=a.out_dir.resolve();d.mkdir(parents=True,exist_ok=True);b=a.bin_dir.resolve()
    rows=[]
    for kind in ("smooth-motion","edges","dark-grain","flat"):
        raw=input_clip(kind);(d/(kind+".yuv")).write_bytes(raw)
        av,ay,l=ac.encode(raw);dv,dy,_=dc.encode(raw)
        # Keep the streams separate. Compare actual bytes, not a predicted rate.
        check_decode(b,d,kind+"-ac",av,ay);check_decode(b,d,kind+"-dc",dv,dy)
        am=measure(raw,av,ay);dm=measure(raw,dv,dy)
        row=dict(clip=kind,input_sha256=sha(raw),ac=am,dc=dm,
                 ac_blocks=sum(f["ac_improved_blocks"] for f in l["frames"]),
                 dual_decode_exact=True,diagnostic_route="F01" if am["cost"]<dm["cost"] else "E02")
        rows.append(row);print(json.dumps(row),flush=True)
    report=dict(schema="gpu-av1-f01-developer-holdout-v1",lambda_sse_per_bit=128,
                route_scope="diagnostic complete-stream choice only; not an admitted mixed-profile codec",
                rows=rows,decoder_hashes={x:sha((b/x).read_bytes()) for x in ("aomdec","dav1d")})
    (d/"holdout.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
if __name__=="__main__": main()
