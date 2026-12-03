#!/usr/bin/env python3
"""Targeted candidate mapping, expected arithmetic rejection and projection parity."""
import argparse,ctypes as C,json,pathlib
from unittest.mock import patch
from test_native import NativeCPU,codec,need,reject,sha
import inverse_scalar
import inverse_cli as abi

def main():
    p=argparse.ArgumentParser();p.add_argument("--library",required=True,type=pathlib.Path)
    p.add_argument("--output",required=True,type=pathlib.Path);a=p.parse_args()
    backend=NativeCPU(a.library);projection_checks=0
    for n in (32,64):
        for k in range(8):
            src=[(i*17+k*31)%256 if k<6 else (255 if (i+k)%2 else 0) for i in range(n*n)]
            rec=[(i*13+k*7)%256 if k<6 else (0 if (i+k)%2 else 255) for i in range(n*n)]
            residual=[a-b for a,b in zip(src,rec)];expected=[0]*1024;expected[0]=-1023+k*251
            for pos in codec.ac.SCAN[1:]:
                basis=codec.ac.inverse_basis(n,pos);norm=sum(x*x for x in basis)
                q=codec.dc.clip(codec.ac.round_ratio(32*sum(a*b for a,b in zip(residual,basis)),norm),-63,63)
                expected[pos]=q
                if q:residual=[x-codec.ac.round_ratio(q*b,32) for x,b in zip(residual,basis)]
            need(backend.project_coeff(n,src,rec,expected[0])==expected,"exact projection")
            need(backend.sse(n,src,rec)==sum((a-b)**2 for a,b in zip(src,rec)),"SSE")
            projection_checks+=1
    def descriptor(q):
        coeff=[0]*1024;coeff[0]=233;coeff[1]=q
        return dict(size=32,qindex=128,ordinal=7,coeff=coeff,prediction=[128]*1024)
    group=[descriptor(12),descriptor(-12)];original=backend.inverse
    # Mock only the transport result of one candidate; preserve real output
    # of its sibling and verify candidate ticket -> logical ordinal mapping.
    def one_reject(inp,out,count,threads):
        rc=original(inp,out,count,threads)
        C.cast(out,C.POINTER(C.c_int32))[abi.OUT+1]=258
        return rc
    with patch.object(backend,"inverse",one_reject):
        a0,a1=backend.candidates(group)
    need(a0==inverse_scalar.inverse(group[0]),"valid sibling altered")
    need(a1==dict(ordinal=7,status="NONCONFORMING_ARITHMETIC",axis="row",vector=0,stage=2,operation=0,component=0),"rejection location or identity")
    def bad_identity(inp,out,count,threads):
        rc=original(inp,out,count,threads)
        C.cast(out,C.POINTER(C.c_int32))[0]=99
        return rc
    with patch.object(backend,"inverse",bad_identity):
        reject(lambda:backend.candidates(group))
    def reject_all(inp,out,count,threads):
        rc=original(inp,out,count,threads)
        ptr=C.cast(out,C.POINTER(C.c_int32))
        for i in range(count):ptr[i*abi.OUT+1]=258
        return rc
    fallback=[]
    for n,plane in ((32,1),(64,0)):
        src=bytes(24+(x*170)//n for y in range(n) for x in range(n));out=bytearray(n*n)
        ctx=(plane,0,0,0,[[0]*3 for _ in range(3)],[0]*3,[[0]*3 for _ in range(3)],[0]*3)
        with patch.object(backend,"inverse",reject_all):
            b=codec.ac.encode_block(src,out,n,0,0,n,0,ctx,native=backend)
        need(b["rejected_mixed"]>0 and not any(b["coeff"][1:]),"expected local DC fallback")
        need(bytes(out)==bytes(b["recon"]),"fallback pixels")
        fallback.append(dict(size=n,rejected_mixed=b["rejected_mixed"],dc=b["coeff"][0]))
    report=dict(schema="gpu-av1-g06g-candidate-delta-v1",projection_sse_checks=projection_checks,
        one_candidate_rejection_location=True,invalid_ticket_rejected=True,all_mixed_rejection_fallback=fallback,
        library_sha256=sha(a.library.read_bytes()),scope="actual native math plus injected transport arithmetic status/identity, not physical GPU fault or naturally occurring arithmetic rejection")
    a.output.write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(report))
if __name__=="__main__":main()
