#!/usr/bin/env python3
"""Targeted G02 F02 scoring delta and G03 remaining-work feasibility."""
import argparse,json,pathlib,statistics,time
from unittest.mock import patch
from test_native import NativeCPU,codec,rawframe,fresh,compare,check_case,need,sha,reject

def scalar_score(n,src,pred,candidates):
    return min((sum((a-codec.dc.clip(b+r,0,255))**2 for a,b in zip(src,pred)),abs(q),q,r)
               for r,q in candidates)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--library",required=True,type=pathlib.Path)
    p.add_argument("--bin-dir",required=True,type=pathlib.Path)
    p.add_argument("--prior",required=True,type=pathlib.Path)
    p.add_argument("--out-dir",required=True,type=pathlib.Path)
    a=p.parse_args();d=a.out_dir.resolve();d.mkdir(parents=True,exist_ok=True)
    prior=json.loads(a.prior.read_text());backend=NativeCPU(a.library)
    checks=0
    for n in (32,64):
        for k in range(8):
            src=[(i*17+k*31)%256 for i in range(n*n)]
            pred=[(i*13+k*7)%256 for i in range(n*n)]
            pairs={(codec.dc.dc(q,n),q) for q in (-1023,-63,-1,0,1,1023)}
            need(backend.inter_score(n,src,pred,pairs)==scalar_score(n,src,pred,pairs),"inter score parity")
            checks+=1
        src=[128]*(n*n);pairs={(codec.dc.dc(q,n),q) for q in (-1,0,1)}
        need(backend.inter_score(n,src,src,pairs)==(0,0,0,0),"inter tie")
        checks+=1
        reject(lambda:backend.inter_score(n,src,src,{(1,0)}))
    rows=[]
    orig=backend.inverse
    for name,n,keys,scene in [("motion3",3,(0,),False),("reset4",4,(0,2),True),("fresh3",3,(0,2),False)]:
        raw=b"".join(fresh(t) if name=="fresh3" else rawframe(t,scene) for t in range(n))
        expected=next(r for r in prior["rows"] if r["case"]==name)
        ref=None;measure={"scalar_score":[],"native_score":[]}
        for j in range(3 if name!="fresh3" else 1):
            for mode in (("scalar_score","native_score") if j%2==0 else ("native_score","scalar_score")):
                times=[]
                def timed(*args):
                    t=time.perf_counter();r=orig(*args);times.append((time.perf_counter()-t)*1000);return r
                backend.inverse=timed
                start=time.perf_counter()
                if mode=="scalar_score":
                    with patch.object(backend,"inter_score",scalar_score):
                        v,y,l,phase=codec.encode(raw,keys,native_cpu=backend)
                else:v,y,l,phase=codec.encode(raw,keys,native_cpu=backend)
                wall=(time.perf_counter()-start)*1000
                backend.inverse=orig
                if ref is None:ref=(v,y,l)
                need((v,y)==ref[:2],"delta bytes/pixels");compare(l,ref[2])
                need((sha(v),sha(y))==(expected["ivf_sha256"],expected["recon_sha256"]),"prior hash")
                sample=dict(wall_ms=wall,phase=phase,
                   inter_phases=[f["inverse_phase_ms"] for f in l["frames"] if not f["key"]],
                   ac_native_dispatch_ms=sum(times),ac_native_dispatch_count=len(times))
                measure[mode].append(sample)
                print(json.dumps(dict(case=name,repeat=j,mode=mode,**sample)),flush=True)
        v,y,l=ref;row=check_case(raw,keys,v,y,l,a.bin_dir.resolve(),d,name)
        row["observations"]=measure
        row["wall_median_ms"]={k:statistics.median(x["wall_ms"] for x in v) for k,v in measure.items()}
        row["native_dispatch_median_ms"]=statistics.median(x["ac_native_dispatch_ms"] for x in measure["native_score"])
        row["native_dispatch_fraction"]=row["native_dispatch_median_ms"]/row["wall_median_ms"]["native_score"]
        rows.append(row)
    report=dict(schema="gpu-av1-g06g-inter-score-delta-v1",rows=rows,
        score_checks=checks,invalid_score_controls=2,
        prior_sha256=sha(a.prior.read_bytes()),library_sha256=sha(a.library.read_bytes()),
        scope="same native CPU backend, unchanged F02 candidate set and ties; timing includes ctypes dispatch; native AC dispatch share is diagnostic not a strict GPU bound; no GPU")
    (d/"delta.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(dict(report=str(d/"delta.json"),sha256=sha((d/"delta.json").read_bytes()))))
if __name__=="__main__":main()
