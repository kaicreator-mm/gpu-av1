#!/usr/bin/env python3
"""Offline residual feasibility with accepted reconstructed references; no wire or RD claim."""
import argparse,ctypes as C,json,pathlib,sys
from bisect import bisect_left
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"g06f"/"integration"))
from smoke import rawframe
import codec
sys.path.insert(0,str(HERE.parents[1]/"g06g"/"native"))
from backend import NativeCPU
sys.path.insert(0,str(HERE))
from test_motion import Result,planes,sha,need

def block(data,w,off,x,y,n):
    return [v for j in range(n) for v in data[off+(y+j)*w+x:off+(y+j)*w+x+n]]
def score(native,src,pred,n,ordinal):
    avg=sum(a-b for a,b in zip(src,pred))/len(src)
    levels=codec.inter.LEVELS[n];j=bisect_left(levels,(avg,-10000))
    pairs=set(levels[max(0,j-2):min(len(levels),j+3)]+[(0,0)])
    sse,_,q,r=native.inter_score(n,src,pred,pairs)
    def desc(v):return dict(size=n,qindex=128,ordinal=ordinal,coeff=v,prediction=pred)
    dc=[0]*1024;dc[0]=q
    result=native.candidates([desc(dc)])[0]
    need(result["status"]=="OK" and native.sse(n,src,result["recon"])==sse,"DC exact")
    full=native.project_coeff(n,src,result["recon"],q)
    short=[0]*1024
    for pos in codec.ac.SCAN[:5]:short[pos]=full[pos]
    group=[]
    for v in (short,full):
        if v!=dc and v not in group:group.append(v)
    best=(sse,0,tuple(dc))
    if group:
        for v,o in zip(group,native.candidates([desc(v) for v in group])):
            if o["status"]=="NONCONFORMING_ARITHMETIC":continue
            need(o["status"]=="OK","native result")
            s=native.sse(n,src,o["recon"])
            best=min(best,(s,1,tuple(v)))
    return native.sse(n,src,pred),sse,best[0],best[1]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--motion-library",required=True,type=pathlib.Path)
    p.add_argument("--native-library",required=True,type=pathlib.Path)
    p.add_argument("--accepted-recon",required=True,type=pathlib.Path)
    p.add_argument("--output",required=True,type=pathlib.Path)
    a=p.parse_args()
    frames=a.accepted_recon.read_bytes()
    need(sha(frames)=="c68af7fb6c854999891d9884be7acb37e8925127cb3fe863d29884d3389a0de1","accepted reconstruction")
    native=NativeCPU(a.native_library)
    fn=C.CDLL(str(a.motion_library.resolve())).motion_search
    fn.argtypes=[C.c_void_p,C.c_void_p,C.c_int,C.c_int,C.c_int,C.c_int,C.c_int,C.POINTER(Result)]
    fn.restype=C.c_int
    rows=[];N=73728;w,h=192,256
    for i in (1,2):
        ref=frames[(i-1)*N:i*N];src=rawframe(i)
        ins=C.create_string_buffer(src);refs=C.create_string_buffer(ref)
        totals={"zero":[0,0,0,0],"motion":[0,0,0,0]};vectors=[]
        for by in range(4):
            for bx in range(3):
                r=Result();need(fn(ins,refs,w,h,bx,by,16,C.byref(r))==0,"motion search")
                vectors.append([r.dx,r.dy])
                for p,(off,pw,ph) in enumerate(planes(w,h)):
                    n=64 if p==0 else 32;s=1 if p==0 else 2
                    x,y=bx*n,by*n;raw=block(src,pw,off,x,y,n)
                    for mode,dx,dy in (("zero",0,0),("motion",r.dx,r.dy)):
                        pred=block(ref,pw,off,x+dx//s,y+dy//s,n)
                        v=score(native,raw,pred,n,i*36+(by*3+bx)*3+p)
                        totals[mode]=[a+b for a,b in zip(totals[mode],v)]
        row=dict(frame=i,input_sha256=sha(src),reference_sha256=sha(ref),vectors=vectors,
            zero=dict(zip(("prediction_sse","dc_sse","ac_sse","mixed_selected"),totals["zero"])),
            motion=dict(zip(("prediction_sse","dc_sse","ac_sse","mixed_selected"),totals["motion"])))
        rows.append(row);print(json.dumps(row),flush=True)
    report=dict(schema="gpu-av1-g06h-offline-residual-v1",rows=rows,
        motion_library_sha256=sha(a.motion_library.read_bytes()),native_library_sha256=sha(a.native_library.read_bytes()),
        scope="offline residual SSE only, independent per-frame fixed accepted reconstructed reference, no closed loop for modified recon, no MV or AC syntax/bitrate/RD, no GPU")
    a.output.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(dict(report=str(a.output),sha256=sha(a.output.read_bytes()))))
if __name__=="__main__":main()
