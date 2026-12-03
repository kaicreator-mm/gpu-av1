#!/usr/bin/env python3
"""Diagnostic exact DC CPU shortcut, not a new admitted production route.
It exploits the already accepted E02 constant DC residual arithmetic rather than
doing the full E01 separable transform for every DC-only inter block.
"""
import argparse,json,pathlib,time
from unittest.mock import patch
from smoke import rawframe,sha
import codec

class DCExactInverse:
    def inverse_batch(self,index,descriptors):
        if len(descriptors)!=36:raise ValueError("unexpected batch count")
        results=[]
        for i,b in enumerate(descriptors):
            n=b["size"];q=b["coeff"][0]
            if (n!=(64 if i%3==0 else 32) or b["qindex"]!=128 or
                b["ordinal"]!=index*36+i or len(b["coeff"])!=1024 or
                type(q) is not int or abs(q)>1023 or any(b["coeff"][1:]) or
                len(b["prediction"])!=n*n):
                raise ValueError("DC-only descriptor required")
            deq=codec.dc.clip((-1 if q<0 else 1)*((abs(q*140)&0xffffff)//(2 if n==32 else 4)),-32768,32767)
            r=codec.dc.dc(q,n)
            results.append(dict(status="OK",ordinal=b["ordinal"],dequant=[deq]+[0]*1023,
                residual=[r]*(n*n),recon=[codec.dc.clip(p+r,0,255) for p in b["prediction"]]))
        return results

def main():
    p=argparse.ArgumentParser();p.add_argument("--reference",type=pathlib.Path,required=True)
    p.add_argument("--output",type=pathlib.Path,required=True);a=p.parse_args()
    old=json.loads(a.reference.read_text())
    # Same deterministic warm basis policy as GPU comparison. CPU-only.
    for n in (64,32):
        for pos in codec.ac.SCAN[1:]:codec.ac.inverse_basis(n,pos)
    rows=[]
    for name,n,keys,scene in [("motion3",3,(0,),False),("reset4",4,(0,2),True)]:
        raw=b"".join(rawframe(t,scene) for t in range(n))
        t=time.monotonic();v,y,l,phase=codec.encode(raw,keys,backend=DCExactInverse())
        wall=(time.monotonic()-t)*1000
        ref=next(r for r in old["rows"] if r["case"]==name)
        assert (sha(raw),sha(v),sha(y))==(ref["input_sha256"],ref["ivf_sha256"],ref["recon_sha256"])
        row=dict(case=name,cpu_dc_wall_ms=wall,phase_ms=phase,
            inter_phases=[f["inverse_phase_ms"] for f in l["frames"] if not f["key"]],
            ivf_sha256=sha(v),recon_sha256=sha(y),exact_prior=True)
        rows.append(row);print(json.dumps(row),flush=True)
    # Actual coordinator failure test: no inter reference commit or return on
    # an invalid completion; no later batch dispatch. Keep the keyframe local.
    class InvalidBatch:
        def __init__(self):self.calls=[]
        def inverse_batch(self,index,descriptors):
            self.calls.append(index)
            result=DCExactInverse().inverse_batch(index,descriptors)
            result[0]["status"]="FAIL"
            return result
    raw=b"".join(rawframe(t) for t in range(3));bad=InvalidBatch();published=[]
    publish=codec.inter.ReferenceChain.publish
    def trace(self,index,key,recon):
        published.append(index);return publish(self,index,key,recon)
    with patch.object(codec.inter.ReferenceChain,"publish",trace):
        try:codec.encode(raw,(0,),backend=bad)
        except ValueError as e:assert "inverse status/ordinal" in str(e)
        else:raise AssertionError("failed completion accepted")
    assert bad.calls==[1] and published==[0]
    report=dict(schema="gpu-av1-dc-shortcut-probe-v1",rows=rows,
                prior_reference_sha256=sha(a.reference.read_bytes()),
                failed_completion=dict(dispatched=bad.calls,committed_internal=published,
                    inter_reference_published=False,stream_returned=False),
                scope="separate CPU-only diagnostic on same host, not statistically matched repeated performance; no GPU launch or production route")
    a.output.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(dict(report=str(a.output),sha256=sha(a.output.read_bytes()))))
if __name__=="__main__":main()
