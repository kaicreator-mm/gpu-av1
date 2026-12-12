import argparse,random
from pathlib import Path
from backend import NativeCPU
import ac_wire as ac
from byte_score_bridge import ByteScore
def main():
    p=argparse.ArgumentParser();p.add_argument("lib",type=Path);a=p.parse_args()
    native=NativeCPU(a.lib,(640,384),max_frames=4,qindex=208,hardware_mode="reference",lane_cpu=15)
    bridge=ByteScore(native);rng=random.Random(208);count=0
    for n in (16,32,64):
        for j in range(12):
            src=rng.randbytes(n*n);pred=rng.randbytes(n*n);size=min(n,32)**2
            a0=[0]*size;a1=[0]*size;a0[0]=j-5;a1[0]=j-5;a1[ac.scan_for(n)[1]]=1
            vectors=[a0,a1]
            ref=native.candidates([dict(size=n,qindex=208,ordinal=0,coeff=v,prediction=list(pred)) for v in vectors])
            got=bridge(n,src,pred,vectors,0)
            for r,x in zip(ref,got):
                assert r["status"]==x["status"] and r["ordinal"]==x["ordinal"]
                if r["status"]=="OK":
                    assert x["recon"]==bytes(r["recon"]) and x["sse"]==sum((a-b)**2 for a,b in zip(src,x["recon"]))
                count+=1
    print("byte_score_native_exact",count)
if __name__=="__main__":main()
