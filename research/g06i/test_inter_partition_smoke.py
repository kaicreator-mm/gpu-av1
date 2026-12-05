"""One combined CPU I/P/P development smoke with mixed adaptive partitions."""
import argparse,json,subprocess
from pathlib import Path
from encode_cli import build,execute,NativeCPU,sha,need
import adaptive_partition as ap
import check_wire
G=(640,384)
def fixture(native):
    w,h=G
    raw=bytes(45+(x*3+y*5)%130 if (x//64+y//64)%2 else 85+((x//32+y//32)%2)*45 for y in range(h) for x in range(w))
    raw+=bytes(64+(x*3+y*7+p*23)%128 for p in (0,1) for y in range(h//2) for x in range(w//2))
    _,ref,_=ap.encode_frame(raw,0,native,G)
    def changed(previous,phase):
        out=bytearray(previous);off=0
        for p in range(3):
            s=1 if not p else 2;pw,ph=w//s,h//s
            for y in range(ph):
                for x in range(pw):
                    if (x*s//64+y*s//64+phase)%3==0:
                        v=(55 if (x*s//32+y*s//32)%2 else -55) if not p else (18 if (x*s//32+y*s//32)%2 else -18)
                        o=off+y*pw+x;out[o]=max(0,min(255,previous[o]+v))
            off+=pw*ph
        return bytes(out)
    p1=changed(ref,0);_,ref1,_=ap.encode_frame(p1,1,native,G,ref,True)
    return raw+p1+changed(ref1,1)
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--bin-dir",type=Path,required=True)
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    lib,motion,_=build(a.out/"build");n=NativeCPU(lib,G,max_frames=8,qindex=160)
    raw=fixture(n)
    v,y,l,m=execute(raw,(0,),n,motion,adaptive=True,adaptive_inter=True,rd_zero=True)
    f=a.out/"adaptive-inter.ivf";f.write_bytes(v)
    rec,fs,limits=check_wire.parse(v,"motion",lambda b:n.candidates([b])[0],G,max_frames=8,qindex=160,adaptive=True,adaptive_inter=True)
    need(rec==y,"developer parser reconstruction")
    rows=[]
    for fr,parsed in zip(l["frames"],fs):
        blocks=fr["blocks"];splits=[b["split"] for b in blocks]
        need(parsed["stats"]["partitions"]==splits,"actual partition parity")
        if not fr["key"]:
            need(0<sum(splits)<len(splits),"mixed inter partition")
            need(parsed["reference_sha256"]==fr["reference_sha256"],"actual LAST")
        rows.append(dict(key=fr["key"],split=sum(splits),whole=len(splits)-sum(splits),skip_leaves=sum(x["skip"] for b in blocks for x in b["leaves"]),sse=fr["sse"]))
    print("ACTUAL WIRE",len(v),rows,flush=True)
    for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
        p=subprocess.run([str(a.bin_dir/exe)]+args,capture_output=True,timeout=30)
        need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
        data=Path(str(f)+"."+suf).read_bytes()
        if data!=y:print("MISMATCH",exe,len(data),len(y),next((i for i,(u,z) in enumerate(zip(data,y)) if u!=z),None),flush=True)
        need(data==y,"decoder "+exe)
    report=dict(scope="CPU synthetic I/P/P development smoke; identity GLOBALMV, no nonzero partition MV or GPU",geometry=G,qindex=160,
        frames=rows,bytes=len(v),input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),dual_decoder_exact=True)
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("REPORT",json.dumps(report),flush=True)
if __name__=="__main__":main()
