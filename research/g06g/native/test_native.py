#!/usr/bin/env python3
"""G01/G02 actual bounded developer tests, disjoint input and matched practical CPU runs."""
import argparse,hashlib,json,pathlib,sys,time,statistics
from unittest.mock import patch
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"g06f"/"integration"))
from smoke import rawframe,check_case,sha
import codec
from cpu_dc_probe import DCExactInverse
sys.path.insert(0,str(HERE))
from backend import NativeCPU
import inverse_scalar
from contextlib import contextmanager

def need(x,m):
    if not x:raise AssertionError(m)
def reject(f):
    try:f()
    except (RuntimeError,ValueError):return
    raise AssertionError("invalid input accepted")
def compare(l,r):
    for a,b in zip(l["frames"],r["frames"]):
        for key in ("blocks","tile","slots","generation","recon_sha256"):
            need(a[key]==b[key],"ledger mismatch "+key)
def fresh(t):
    b=bytearray()
    for p in range(3):
        w,h=(192,256) if p==0 else (96,128)
        for y in range(h):
            for x in range(w):
                v=16+((x//5+3*(y//11)+t*9+p*25)%70)
                if x>=39+t*13:v+=80
                if t==2:v=250-v
                b.append(v)
    return bytes(b)

def main():
    a=argparse.ArgumentParser()
    a.add_argument("--library",type=pathlib.Path,required=True)
    a.add_argument("--bin-dir",type=pathlib.Path,required=True)
    a.add_argument("--out-dir",type=pathlib.Path,required=True)
    a.add_argument("--repeats",type=int,default=3,choices=(1,2,3))
    a=a.parse_args();d=a.out_dir.resolve();d.mkdir(parents=True,exist_ok=True)
    native=NativeCPU(a.library)
    scalar_inverse=inverse_scalar.inverse
    # DC shortcut only for the scalar comparison, including AC key DC candidate.
    def scalar_dc(b):
        if not any(b["coeff"][1:]):
            n=b["size"];q=b["coeff"][0];r=codec.dc.dc(q,n)
            deq=codec.dc.clip((-1 if q<0 else 1)*((abs(q*140)&0xffffff)//(2 if n==32 else 4)),-32768,32767)
            return dict(status="OK",ordinal=b["ordinal"],dequant=[deq]+[0]*1023,
                        residual=[r]*(n*n),recon=[codec.dc.clip(p+r,0,255) for p in b["prediction"]])
        return scalar_inverse(b)
    checks=0
    for n in (32,64):
        for k,q in enumerate((-1023,-379,-64,-1,0,1,63,236,1023)):
            group=[]
            for sign in (-1,1):
                v=[0]*1024;v[0]=q
                for j,pos in enumerate(codec.ac.SCAN[1:]):v[pos]=sign*(-1 if j%2 else 1)*(63 if k in (0,8) else (j*7+k*3)%64)
                group.append(dict(size=n,qindex=128,ordinal=k,coeff=v,prediction=[(j*17+k*23)%256 for j in range(n*n)]))
            need(native.candidates(group)==[scalar_inverse(b) for b in group],"distinct ticket parity")
            checks+=2
    valid=group[0]
    for bad in (dict(valid,size=16),dict(valid,qindex=127),dict(valid,ordinal=144),
                dict(valid,coeff=[1024]+[0]*1023),dict(valid,coeff=[0,64]+[0]*1022),
                dict(valid,coeff=[0]*1023+[1]),dict(valid,prediction=[256]*4096),
                dict(valid,prediction=[True]*4096)):
        before=dict(native.calls);reject(lambda:native.candidates([valid,bad]))
        need(native.calls==before,"invalid dispatch")
    reject(lambda:native.candidates([]));reject(lambda:native.candidates([valid]*3))
    original=native.inverse
    native.inverse=lambda *args:1
    reject(lambda:native.candidates(group))
    native.inverse=original
    # DC tie/clip cases, independently compute exhaustive scalar optimum.
    dc_checks=0
    for n in (32,64):
        for pred in (0,127,255):
            for pix in (0,1,127,128,254,255):
                samples=[pix]*(n*n)
                q=min(codec.dc.LEVELS[n],key=lambda z:((pix-codec.dc.clip(pred+z[1],0,255))**2,abs(z[0]),z[0]))[0]
                need(native.select_dc(n,samples,pred)==q,"DC tie mismatch");dc_checks+=1
    rows=[]
    for name,n,keys,scene in [("motion3",3,(0,),False),("reset4",4,(0,2),True),("fresh3",3,(0,2),False)]:
        raw=b"".join(fresh(t) if name=="fresh3" else rawframe(t,scene) for t in range(n))
        runs={"scalar":[],"native":[]};ref=None
        for j in range(a.repeats if name!="fresh3" else 1):
            for mode in (("scalar","native") if j%2==0 else ("native","scalar")):
                start=time.perf_counter()
                if mode=="scalar":
                    with patch.object(inverse_scalar,"inverse",scalar_dc):
                        v,y,l,phase=codec.encode(raw,keys,backend=DCExactInverse())
                else:v,y,l,phase=codec.encode(raw,keys,native_cpu=native)
                wall=(time.perf_counter()-start)*1000
                if ref is None:ref=(v,y,l)
                need((v,y)==ref[:2],"IVF/recon mismatch");compare(l,ref[2])
                runs[mode].append(dict(wall_ms=wall,phase=phase))
                print(json.dumps(dict(case=name,repeat=j,mode=mode,wall_ms=wall)),flush=True)
        v,y,l=ref
        row=check_case(raw,keys,v,y,l,a.bin_dir.resolve(),d,name)
        row["runs"]=runs;row["medians_ms"]={m:statistics.median(x["wall_ms"] for x in z) for m,z in runs.items()}
        rows.append(row)
    # Actual coordinator failure in candidate backend: no key/reference publication.
    original=native.candidates;published=[];orig_pub=codec.inter.ReferenceChain.publish
    def fail(b):raise RuntimeError("injected native dispatch failure")
    def trace(self,index,key,recon):
        published.append(index);return orig_pub(self,index,key,recon)
    with patch.object(native,"candidates",fail),patch.object(codec.inter.ReferenceChain,"publish",trace):
        reject(lambda:codec.encode(fresh(0)+fresh(1),(0,),native_cpu=native))
    need(not published,"failed key published")
    report=dict(schema="gpu-av1-g06g-native-v1",checks=checks,dc_ties=dc_checks,invalid_controls=11,
        failed_key_no_publication=True,rows=rows,calls=native.calls,library_sha256=sha(a.library.read_bytes()),
        scope="developer native route, single-core CPU0 research affinity; actual dual decoder and adapted byte parser; no GPU")
    (d/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(dict(report=str(d/"report.json"),sha256=sha((d/"report.json").read_bytes()))))
if __name__=="__main__":main()
