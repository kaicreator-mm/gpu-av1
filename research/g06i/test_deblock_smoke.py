"""CPU-only actual deblock wire smoke, including post-filter LAST."""
import argparse,json,subprocess
from pathlib import Path
from encode_cli import build,execute,NativeCPU,sha,need
from codec_aligned import codec
import adaptive_partition as ap
import check_wire,deblock
G=(640,384)
def fixture(geometry,adaptive):
    w,h=geometry
    data=bytearray()
    for p in range(3):
        s=1 if p==0 else 2;pw,ph=w//s,h//s
        for y in range(ph):
            for x in range(pw):
                xx,yy=x*s,y*s
                v=95+((xx//64+yy//64)%2)*16+p*5
                if adaptive and (xx//64+yy//64)%3==0:
                    v+=((xx//32+yy//32)%2)*30
                data.append(v)
    raw=bytes(data)
    # Independent P source; do not use the unfiltered reconstruction as truth.
    second=bytes(min(255,v+(2 if i%w<w//2 else 0)) for i,v in enumerate(raw))
    return raw+second
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);p.add_argument("--bin-dir",type=Path,required=True)
    p.add_argument("--hd",action="store_true")
    a=p.parse_args();a.out.mkdir(parents=True,exist_ok=False)
    geometry=(1920,1080) if a.hd else G
    lib,motion,_=build(a.out/"build");n=NativeCPU(lib,(1920,1088) if a.hd else G,max_frames=4 if a.hd else 8,qindex=160)
    rows=[]
    for adaptive in ((False,) if a.hd else (False,True)):
        raw=fixture(geometry,adaptive);name="adaptive" if adaptive else "fixed"
        opts=dict(adaptive=adaptive,adaptive_inter=adaptive,deblock_level=32,deblock_chroma=24,deblock_sharpness=2)
        v,y,l,m=execute(raw,(0,),n,motion,visible_geometry=geometry,**opts)
        f=a.out/(name+".ivf");f.write_bytes(v)
        rec,fs,limits=check_wire.parse(v,"motion",lambda b:n.candidates([b])[0],geometry,max_frames=4 if a.hd else 8,qindex=160,**opts)
        need(rec==y,"developer reconstruction")
        frames=l["frames"];k=frames[0]["deblock"]
        need(k["pre_filter_sha256"]!=k["post_filter_sha256"],"filter changed key")
        need(frames[1]["reference_sha256"]==k["reference_sha256"]==fs[1]["reference_sha256"],"post-filter LAST")
        print("WIRE",name,len(v),"key",k,"P",frames[1]["deblock"],flush=True)
        for exe,args,suf in [("aomdec",["--i420","--rawvideo","--threads=1","-o",str(f)+".aom",str(f)],"aom"),("dav1d",["-q","--threads","1","--strict","1","--muxer","yuv","-i",str(f),"-o",str(f)+".dav"],"dav")]:
            p=subprocess.run([str(a.bin_dir/exe)]+args,capture_output=True,timeout=30)
            need(p.returncode==0,(exe,p.stderr.decode(errors="replace")))
            data=Path(str(f)+"."+suf).read_bytes()
            if data!=y:
                print("MISMATCH",name,exe,len(data),len(y),next((i for i,(u,z) in enumerate(zip(data,y)) if u!=z),None),flush=True)
                (a.out/(name+".expected")).write_bytes(y)
            need(data==y,"decoder "+exe)
        rows.append(dict(case=name,bytes=len(v),input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),
            frames=[f["deblock"] for f in frames],dual_decoder_exact=True))
    report=dict(scope="CPU deblock development smoke; fixed and adaptive blocks including fixed native1080 when selected; no CDEF/restoration or GPU runtime",geometry=geometry,qindex=160,rows=rows)
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("REPORT",json.dumps(report),flush=True)
if __name__=="__main__":main()
