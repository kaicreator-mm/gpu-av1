#!/usr/bin/env python3
"""F02 developer end-to-end smoke, not an independent Oracle."""
import argparse,hashlib,json,pathlib,subprocess,math
import inter_wire as inter
import dc_wire as dc

def sha(data): return hashlib.sha256(data).hexdigest()
def generated():
    # Original synthetic gradient, moving edge, and explicit scene change.
    frames=[]
    for t in range(4):
        out=bytearray()
        for p in range(3):
            w,h=(192,256) if p==0 else (96,128)
            for y in range(h):
                for x in range(w):
                    base=70+(x+7*t)//4+(y+3*t)//8 if p==0 else 100+(x+2*t+p*11)%45
                    if p==0 and x>=85+8*t: base+=30
                    if t>=2: base=255-base
                    out.append(max(0,min(255,base)))
        frames.append(bytes(out))
    return frames

def reject(fn,reason):
    try: fn()
    except ValueError as e:
        if reason not in str(e): raise
    else: raise AssertionError("expected "+reason)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--bin-dir",required=True,type=pathlib.Path)
    p.add_argument("--out-dir",required=True,type=pathlib.Path)
    a=p.parse_args();d=a.out_dir.resolve();d.mkdir(parents=True,exist_ok=True);b=a.bin_dir.resolve()
    fs=generated();rows=[]
    state=inter.ReferenceChain()
    reject(lambda:state.get(0,0),"missing valid")
    reject(lambda:state.publish(0,False,fs[0]),"first frame")
    reject(lambda:state.publish(0,True,b"x"),"invalid reference")
    assert state.next_index==0 and state.slots==[None]*8
    state.publish(0,True,fs[0])
    reject(lambda:state.get(1,0),"stale reference")
    reject(lambda:state.get(2,1),"stale reference")
    assert state.get(1,1)==fs[0]
    state.publish(1,True,fs[1])
    reject(lambda:state.get(2,1),"stale reference")
    assert state.get(2,2)==fs[1]
    reject(lambda:inter.encode(fs[0],(0,)),"unsupported frame count")
    reject(lambda:inter.encode(fs[0]+fs[1],(1,)),"invalid explicit")
    reject(lambda:inter.encode(fs[0]+fs[1],(0,0)),"invalid explicit")
    def verify(name,v,y):
        f=d/(name+".ivf");f.write_bytes(v)
        hashes={}
        for enc,cmd in [
            ("aom",[b/"aomdec","--i420","--rawvideo","--threads=1","-o",d/(name+".aom.yuv"),f]),
            ("dav",[b/"dav1d","-q","--threads","1","--strict","1","--muxer","yuv","-i",f,"-o",d/(name+".dav.yuv")])]:
            subprocess.run(list(map(str,cmd)),check=True,capture_output=True,timeout=20)
            act=(d/(name+"."+enc+".yuv")).read_bytes()
            assert act==y, name+" "+enc+" reconstruction mismatch"
            hashes[enc]=sha(act)
        return hashes
    for name,raw,keys in [("flat2",bytes([128])*inter.FRAME*2,(0,)),
        ("static3",fs[0]*3,(0,)),("motion3",fs[0]+fs[1]+fs[1],(0,)),
        ("reset4",b"".join(fs),(0,2))]:
        v,y,l=inter.encode(raw,keys)
        v2,y2,l2=inter.encode(raw,keys)
        assert (v,y,l)==(v2,y2,l2)
        cv,cy,_=dc.encode(raw)
        reference_matches=[]
        for i,f in enumerate(l["frames"]):
            if f["key"]: assert f["slots"]==[i]*8
            else:
                assert f["reference_sha256"]==sha(y[(i-1)*inter.FRAME:i*inter.FRAME])
                assert f["slots"][0]==i
                reference_matches.append(i)
        r=dict(case=name,keyframes=list(keys),frames=len(raw)//inter.FRAME,input_sha256=sha(raw),
               inter_bytes=len(v),all_key_bytes=len(cv),inter_sse=sum((a-b)**2 for a,b in zip(raw,y)),
               all_key_sse=sum((a-b)**2 for a,b in zip(raw,cy)),ivf_sha256=sha(v),
               all_key_ivf_sha256=sha(cv),recon_sha256=sha(y),all_key_recon_sha256=sha(cy),
               decoder_hashes=verify(name,v,y),all_key_decoder_hashes=verify(name+"-control",cv,cy),
               slots=[f["slots"] for f in l["frames"]],generations=[f["generation"] for f in l["frames"]],
               reference_matches=reference_matches,deterministic=True,
               nonzero_inter=sum(p["q"]!=0 for f in l["frames"] if not f["key"] for bl in f["blocks"] for p in bl["planes"]))
        rows.append(r);print(json.dumps(r),flush=True)
        (d/(name+".ledger.json")).write_text(json.dumps(l,sort_keys=True))
    report=dict(schema="gpu-av1-f02-developer-smoke-v1",source_spec=inter.SPEC,
                controls=9,rows=rows,binary_sha256={x:sha((b/x).read_bytes()) for x in ("aomdec","dav1d")},
                limitations="fixed 192x256, 8-bit 420, single reference identity GLOBALMV, DC only; not independent parser or production RD")
    (d/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
if __name__=="__main__": main()
