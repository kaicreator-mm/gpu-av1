#!/usr/bin/env python3
"""Offline successor performance probe; never modify accepted codec or use GPU.
Compare exact DC shortcut plus scalar AC vs exact DC shortcut plus accepted
E01 native AC. All candidate decisions, emitted bytes and pixels must match.
"""
import argparse,ctypes as C,hashlib,json,os,pathlib,statistics,struct,sys,time
from unittest.mock import patch
HERE=pathlib.Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"g06f"/"integration"))
from smoke import rawframe,sha
import codec
from cpu_dc_probe import DCExactInverse
# Import after codec to resolve its accepted E01 scalar module.
import inverse_scalar
import inverse_cli
SCALAR=inverse_scalar.inverse

def need(ok,msg):
    if not ok:raise RuntimeError(msg)

class ProbeInverse:
    def __init__(self,lib=None):
        self.lib=lib
        self.calls={"dc":0,"ac":0,"rejected":0}
        self.times={"dc_ms":0.0,"ac_ms":0.0}
        if lib:
            self.fn=lib.inverse_native
            self.fn.argtypes=[C.c_void_p,C.c_void_p,C.c_uint,C.c_int]
            self.fn.restype=C.c_int
    def __call__(self,b):
        n=b["size"];q=b["coeff"][0];p=b["prediction"]
        need(n in (32,64) and b["qindex"]==128 and len(p)==n*n,"profile")
        codec.ac.validate_coeff(b["coeff"])
        t=time.perf_counter()
        if not any(b["coeff"][1:]):
            self.calls["dc"]+=1
            d=codec.dc.clip((-1 if q<0 else 1)*((abs(q*140)&0xffffff)//(2 if n==32 else 4)),-32768,32767)
            r=codec.dc.dc(q,n)
            result=dict(ordinal=b["ordinal"],status="OK",dequant=[d]+[0]*1023,
                        residual=[r]*(n*n),recon=[codec.dc.clip(z+r,0,255) for z in p])
            self.times["dc_ms"]+=(time.perf_counter()-t)*1000
        else:
            self.calls["ac"]+=1
            if self.lib is None:result=SCALAR(b)
            else:
                raw=inverse_cli.packed([b])
                inp=C.create_string_buffer(raw);out=C.create_string_buffer(inverse_cli.OUT*4)
                need(self.fn(inp,out,1,1)==0,"native failed CPU placement/dispatch")
                result=inverse_cli.project([b],out.raw)[0]
            self.times["ac_ms"]+=(time.perf_counter()-t)*1000
        self.calls["rejected"]+=result["status"]!="OK"
        return result

def decisions(l):
    return [[(p["plane"],p["nonzero"] if f["key"] else p["q"])
        for b in f["blocks"] for p in b["planes"]] for f in l["frames"]]

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--library",type=pathlib.Path,required=True)
    p.add_argument("--output",type=pathlib.Path,required=True)
    p.add_argument("--repeats",type=int,default=3,choices=(1,2,3))
    a=p.parse_args()
    need(os.sched_getaffinity(0)=={0},"pin to CPU0 via taskset")
    lib=C.CDLL(str(a.library.resolve()))
    # Full result parity including mixed signed saturated cases and sparse basis.
    checks=0
    for n in (32,64):
        for k,q in enumerate((-1023,-379,-64,-1,0,1,63,236,1023)):
            for mixed in (False,True):
                coeff=[0]*1024;coeff[0]=q
                if mixed:
                    for j,pos in enumerate(codec.ac.SCAN[1:]):
                        coeff[pos]=(-1 if (j+k)%2 else 1)*(63 if k in (0,8) else (j*7+k*3)%64)
                b=dict(size=n,qindex=128,ordinal=checks,coeff=coeff,
                    prediction=[(j*17+k*23)%256 for j in range(n*n)])
                actual=ProbeInverse(lib)(b)
                need(actual==SCALAR(b),"full vector mismatch")
                checks+=1
    # Same warmed scalar basis for both routes, with candidate decisions unchanged.
    for n in (32,64):
        for pos in codec.ac.SCAN[1:]:codec.ac.inverse_basis(n,pos)
    rows=[]
    for name,n,keys,scene in [("motion3",3,(0,),False),("reset4",4,(0,2),True)]:
        raw=b"".join(rawframe(t,scene) for t in range(n))
        expected=None;measurements={"scalar_ac":[],"native_ac":[]}
        for i in range(a.repeats):
            order=("scalar_ac","native_ac") if i%2==0 else ("native_ac","scalar_ac")
            for mode in order:
                inv=ProbeInverse(lib if mode=="native_ac" else None)
                t=time.perf_counter()
                with patch.object(inverse_scalar,"inverse",inv):
                    v,y,l,phase=codec.encode(raw,keys,backend=DCExactInverse())
                wall=(time.perf_counter()-t)*1000
                identity=(v,y,decisions(l),[f["slots"] for f in l["frames"]],
                          [f["generation"] for f in l["frames"]])
                if expected is None:expected=identity
                need(identity==expected,"end-to-end changed decisions or bytes")
                measurements[mode].append(dict(wall_ms=wall,phase_ms=phase,calls=inv.calls,times=inv.times))
                print(json.dumps(dict(case=name,repeat=i,mode=mode,wall_ms=wall,calls=inv.calls,times=inv.times)),flush=True)
        row=dict(case=name,frames=n,bytes=len(expected[0]),input_sha256=sha(raw),
                 ivf_sha256=sha(expected[0]),recon_sha256=sha(expected[1]),exact=True,
                 observations=measurements,
                 medians_ms={m:statistics.median(x["wall_ms"] for x in v) for m,v in measurements.items()})
        rows.append(row)
    report=dict(schema="gpu-av1-ac-native-probe-v1",full_vector_checks=checks,
        affinity=sorted(os.sched_getaffinity(0)),library_sha256=sha(a.library.read_bytes()),rows=rows,
        scope="CPU-only diagnostic using unchanged E01 native arithmetic, DC shortcut and accepted F01/F02 decisions; no production backend, no GPU acceleration claim")
    a.output.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(dict(report=str(a.output),sha256=sha(a.output.read_bytes()))))
if __name__=="__main__":main()
