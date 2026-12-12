"""B01 exact inter DC candidate preparation, opt-in only.

Retain the inherited packed Anchor and native coefficient portfolio. No new
prediction, scoring, projection, quantizer or rate policy.
"""
from bisect import bisect_left
from contextlib import contextmanager
from pathlib import Path
from hashlib import sha256
from unittest.mock import patch
import importlib
from schedule_portfolio import need

def module(pin):
    p=Path(pin["path"]);need(p.is_absolute() and p.resolve()==p and sha256(p.read_bytes()).hexdigest()==pin["sha256"],"threshold pin")
    m=importlib.import_module("_r8_dc_threshold")
    need(Path(m.__file__).resolve()==p,"threshold module identity")
    return m

class PairTable:
    def __init__(self,native,m,variant="auto"):
        self.native=native;self.q=native.qindex
        need(variant in ("auto","scalar","avx2"),"CPU variant")
        self.variant=("avx2" if m.has_avx2() else "scalar") if variant=="auto" else variant
        need(self.variant!="avx2" or m.has_avx2(),"AVX2 capability")
        self.threshold=getattr(m,self.variant);self.tables={};self.calls=0
        for n in (16,32,64):
            levels=native.inter_table(n)
            need(type(levels) is list and levels==sorted(set(levels)) and all(type(r) is int and type(q) is int and -1023<=q<=1023 for r,q in levels),"inherited DC levels")
            # r and q are integers, q >= -1023. The original query is
            # (exact binary64 mean, -10000). For power-of-two block extent
            # ceil(mean) selects the very same first r. Precompute all
            # possible integer thresholds for immutable session Q tables.
            table=[]
            for t in range(-255,256):
                j=bisect_left(levels,(t,-10000))
                table.append(frozenset(levels[max(0,j-2):j+3]+[(0,0)]))
            self.tables[n]=(levels,tuple(levels),tuple(table))
    def pairs(self,n,src,pred):
        need(self.native.qindex==self.q and n in self.tables and len(src)==len(pred)==n*n,"DC pair scope")
        original,frozen,table=self.tables[n]
        need(self.native.inter_table(n) is original,"DC table identity")
        t=self.threshold(src,pred);need(-255<=t<=255,"threshold range")
        self.calls+=1
        # Existing Anchor requires a set and owns sorting/membership checks.
        return set(table[t+255])
    def finish(self):
        need(self.calls>0 and all(tuple(self.native.inter_table(n))==v[1] for n,v in self.tables.items()),"DC lookup retirement")
        return dict(variant=self.variant,pairs=self.calls,qindex=self.q)

@contextmanager
def candidate_scope(encoder,native,pin,variant="auto"):
    ap=encoder.__globals__;original=ap["prepare_candidates"]
    lookup=PairTable(native,module(pin),variant)
    from packed_anchor_adapter import PackedAnchor
    ac=ap["ac"]
    need(isinstance(native.adaptive_anchor,PackedAnchor) and callable(ap.get("d01_portfolio")) and native.d01_byte_pixels is True,"actual packed native candidate scope")
    packed=native.adaptive_anchor
    from adaptive_gpu import AdaptiveGPU
    def prepare(owner,src,pred,n,p,x,y,index,ordinal,prof,rd_zero=False):
        if type(pred) is int:return original(owner,src,pred,n,p,x,y,index,ordinal,prof,rd_zero)
        need(owner is native or getattr(owner,"native",None) is native,"native preparation owner")
        # The actual GPU wraps the native packed provider to count DC work\n        # and poison its transaction on failure. Keep that wrapper, not a\n        # direct native call or a permissive arbitrary wrapper.\n        call=owner.adaptive_anchor\n        exact_gpu=isinstance(owner,AdaptiveGPU) and getattr(call,"__self__",None) is owner and getattr(call,"__func__",None) is AdaptiveGPU.adaptive_anchor\n        need(type(src) is bytes and getattr(owner,"d01_byte_pixels",False) and native.adaptive_anchor is packed and (call is packed or exact_gpu),"inter prepare scope")
        prediction=bytes(pred);pairs=lookup.pairs(n,src,prediction)
        err,q,rec,full=call(n,src,prediction,pairs,ordinal)
        anchor,vectors=ap["d01_portfolio"](full,n,q)
        return dict(src=src,prediction=prediction,n=n,p=p,x=x,y=y,index=index,ordinal=ordinal,prof=prof,rd_zero=rd_zero,
                    anchor=anchor,base=dict(status="OK",ordinal=ordinal,recon=rec,sse=err),vectors=vectors,err=err,q=q,
                    scan=ac.scan_for(n),count=min(n,32)**2)
    with patch.dict(ap,{"prepare_candidates":prepare}):
        yield lookup
