#!/usr/bin/env python3
"""Actual mixed-wire CPU smoke using existing reviewed parser adapted for mixed syntax."""
import argparse,hashlib,json,math,pathlib,subprocess
import codec
import check_wire
import inverse_scalar

def sha(x): return hashlib.sha256(x).hexdigest()
def rawframe(t,scene=False):
    out=bytearray()
    for plane in range(3):
        w,h=(192,256) if plane==0 else (96,128)
        for y in range(h):
            for x in range(w):
                v=82+int(34*math.sin((x+5*t+7*plane)/13))+int(25*math.cos((y+2*t)/21))
                if x>68+4*t:v+=28
                if scene and t>=2:v=255-v
                out.append(max(0,min(255,v)))
    return bytes(out)
def check_case(raw,keys,v,y,l,bin_dir,d,name):
    decoded,frames,limits=check_wire.parse(v,"mixed",inverse_scalar.inverse)
    assert decoded==y
    for i,f in enumerate(frames):
        p=l["frames"][i];assert p["slots"]==f["slots"] and p["generation"]==f["generation"]
        q=[]
        for b in p["blocks"]:
            for plane in b["planes"]:
                a=[0]*1024
                if p["key"]:
                    for pos,val in plane["nonzero"]:a[pos]=val
                else:a[0]=plane["q"]
                q.append(a)
        assert q==f.pop("coeffs")
        if not p["key"]:assert f["reference_sha256"]==sha(y[(i-1)*codec.inter.FRAME:i*codec.inter.FRAME])
    assert all(f["stats"]["max_ac"]>0 for f in frames if not f["type"])
    assert all(f["stats"]["max_ac"]==0 for f in frames if f["type"])
    assert any(f["stats"]["nonzero"]>0 for f in frames if f["type"])
    base=d/name;f=base.with_suffix(".ivf");f.write_bytes(v)
    for exe,args,suf in [
        ("aomdec",["--i420","--rawvideo","--threads=1","-o",str(base)+".aom",str(f)],".aom"),
        ("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(base)+".dav"],".dav")]:
        subprocess.run([str(bin_dir/exe)]+args,check=True,capture_output=True,timeout=20)
        assert pathlib.Path(str(base)+suf).read_bytes()==decoded
    return dict(case=name,bytes=len(v),frames=frames,limits=limits,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),sse=sum((a-b)**2 for a,b in zip(raw,y)),dual_decode_exact=True)
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--bin-dir",type=pathlib.Path,required=True)
    p.add_argument("--out-dir",type=pathlib.Path,required=True)
    a=p.parse_args();d=a.out_dir.resolve();d.mkdir(parents=True,exist_ok=True)
    rows=[]
    for name,n,keys,scene in [("motion3",3,(0,),False),("reset4",4,(0,2),True)]:
        raw=b"".join(rawframe(t,scene) for t in range(n))
        v,y,l,phase=codec.encode(raw,keys)
        row=check_case(raw,keys,v,y,l,a.bin_dir.resolve(),d,name)
        row["phase_ms"]=phase
        (d/(name+".raw.yuv")).write_bytes(raw)
        (d/(name+".recon.yuv")).write_bytes(y)
        rows.append(row);print(json.dumps(row),flush=True)
    (d/"cpu.json").write_text(json.dumps(dict(rows=rows,scope="developer mixed-mode parser adapted from #21/7386874127; CPU-only"),sort_keys=True,indent=2)+"\n")
if __name__=="__main__":main()
