#!/usr/bin/env python3
"""Focused compact residual and full wire parity, no historical matrix."""
import argparse,json,time
from pathlib import Path
from encode_cli import build,execute,NativeCPU,sha
from test_aligned import texture
import ac_wire as ac
def need(x,m):
    if not x:raise AssertionError(m)
def check(native):
    count=0;rejected=0
    for n in (32,64):
        for k in range(12):
            src=[(i*17+k*31)%256 for i in range(n*n)]
            pred=[(i*13+k*7)%256 for i in range(n*n)]
            vectors=[]
            for j in range(2):
                v=[0]*1024
                v[0]=(-1 if k%2 else 1)*(1023 if k<4 else k*9)
                for pos in ac.SCAN[1:5+j*11]:v[pos]=(-1 if (pos+k)%2 else 1)*(63 if k<4 else 1+(pos+k)%31)
                vectors.append(v)
            old=native.candidates([dict(size=n,qindex=128,ordinal=0,coeff=v,prediction=pred) for v in vectors])
            new=native.sparse_recon(n,src,pred,vectors,0)
            for a,b in zip(old,new):
                need(a["status"]==b["status"],"status")
                if a["status"]=="OK":
                    need(a["recon"]==b["recon"] and native.sse(n,src,a["recon"])==b["sse"],"reconstruction/SSE")
                else:
                    need(a==b,"failure identity");rejected+=1
                count+=1
    return count,rejected
def main():
    p=argparse.ArgumentParser();p.add_argument("--out",type=Path,required=True);a=p.parse_args()
    a.out.mkdir(parents=True,exist_ok=False)
    lib,motion,_=build(a.out/"build")
    n=NativeCPU(lib,(640,384),max_frames=8)
    checks,rejects=check(n);print("SPARSE CHECKS",checks,"REJECTIONS",rejects,flush=True)
    raw=b"".join(texture(640,384,t) for t in range(3))
    rows=[];expected=None
    for compact in (False,True,True,False):
        v,y,l,m=execute(raw,(0,),n,motion,fast=True,compact=compact)
        if expected is None:expected=(v,y,l)
        need((v,y,l)==expected,"full compact codec parity")
        rows.append(dict(compact=compact,wall_ms=m["wall_ms"]))
        print(rows[-1],flush=True)
    d=dict(checks=checks,rejected=rejects,ivf_sha256=sha(v),recon_sha256=sha(y),runs=rows,library_sha256=sha(lib.read_bytes()))
    (a.out/"report.json").write_text(json.dumps(d,indent=2,sort_keys=True)+"\n")
    print(json.dumps(d),flush=True)
if __name__=="__main__":main()
