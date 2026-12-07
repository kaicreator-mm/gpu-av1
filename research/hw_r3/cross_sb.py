"""Bounded, actual inter lookahead: fixed GLOBALMV root numeric work only.

Prepares four consecutive SBs, no prior capture, no future entropy context.
Uses existing reference prepare to preserve exact search, native provider
to batch AC. Cache holds results only until exact original consumers.
This is a CPU integration prototype, not general cross-SB or GPU placement.
"""
from contextlib import contextmanager
from unittest.mock import patch
from collections import Counter
import adaptive_partition as ap
from candidate_frontier import Request

class Cross:
    def __init__(self,native,pool,window):
        assert window in (1,4)
        self.n=native;self.pool=pool;self.window=window
        self.prepared={};self.results={};self.stats=Counter();self.active=False
        self.prepare=ap.prepare_candidates;self.choose=ap.choose_sb
        self.ticket=0;self.pending=None
    def key(self,s,pr,n,p,x,y,index,ordinal,zero):
        return (index,ordinal,p,x,y,n,bool(zero),bytes(s),bytes(pr))
    def prime(self,src,g,index,reference,first,visible):
        assert not self.prepared and not self.results and self.pending is None
        w,h=g;waves=[];total=w//64*(h//64)
        for sb in range(first,min(first+self.window,total)):
            bx,by=sb%(w//64),sb//(w//64);x,y=2*bx,2*by
            # Even the bottom padded NONE is a mandatory root; numerical
            # prediction uses padded planes. No speculative split admission.
            ordinal=index*self.n.blocks_per_frame+sb*3;ready=[]
            for p,n in enumerate((64,32,32)):
                pw=w if p==0 else w//2;px=x*(32 if p==0 else 16);py=y*(32 if p==0 else 16)
                s=[v for j in range(n) for v in src[p][(py+j)*pw+px:(py+j)*pw+px+n]]
                pr=ap.reference_prediction(reference,g,p,px,py,n)
                a=self.prepare(self.n,s,pr,n,p,x,y,index,ordinal+p,None,True)
                k=self.key(s,pr,n,p,x,y,index,ordinal+p,True)
                assert k not in self.prepared
                self.prepared[k]=a;self.stats["prepared"]+=1
                if a["vectors"]:
                    ready.append(Request(index,x,y,p,ordinal+p,n,self.n.qindex,bytes(s),bytes(pr),tuple(tuple(v) for v in a["vectors"]),trial=(64,(0,0)),reference_epoch=index-1))
            if ready:waves.append(tuple(ready))
        self.stats["windows"]+=1
        self.stats["peak_prepared"]=max(self.stats["peak_prepared"],len(self.prepared))
        if waves:
            token=self.pool.submit_cross(tuple(waves))
            self.stats["cross_batches"]+=1;self.stats["ordinary_waves_replaced"]+=len(waves)
            for wave in waves:
                for r in wave:
                    assert r not in self.results
                    self.results[r]=self.pool.consume(token,r)
                    self.stats["prefetched_groups"]+=1;self.stats["prefetched_candidates"]+=len(r.vectors)
            self.stats["peak_results"]=max(self.stats["peak_results"],len(self.results))
    def choose_sb(self,src,out,cells,g,bx,by,index,native,reference=None,rd_zero=False,search_raw=None,radius=16,half=False,tx_select=False,intra_tx=False,visible_height=None):
        if reference is not None:
            assert native is self.n and tx_select==2 and rd_zero
            sb=by*(g[0]//64)+bx
            if sb%self.window==0:self.prime(src,g,index,reference,sb,visible_height)
        result=self.choose(src,out,cells,g,bx,by,index,native,reference,rd_zero,search_raw,radius,half,tx_select,intra_tx,visible_height)
        if reference is not None:
            assert not any(k[0]==index and k[1]//3==((index*self.n.blocks_per_frame)//3+sb) for k in self.prepared)
            if sb%self.window==self.window-1 or sb==g[0]//64*(g[1]//64)-1:
                assert not self.prepared and not self.results and self.pending is None
        return result
    def prepare_candidates(self,native,s,pr,n,p,x,y,index,ordinal,prof,rd_zero=False):
        if native is self.n and type(pr) is not int:
            k=self.key(s,pr,n,p,x,y,index,ordinal,rd_zero)
            if k in self.prepared:
                self.stats["prepared_consumed"]+=1
                return dict(self.prepared.pop(k),src=s,prof=prof,rd_zero=rd_zero)
        return self.prepare(native,s,pr,n,p,x,y,index,ordinal,prof,rd_zero)
    def submit(self,requests):
        assert self.pending is None
        hits=[r in self.results for r in requests]
        if any(hits):
            # A fixed root wave was computed together. Partial hit is a
            # contract violation, never a silent recomputation.
            assert all(hits)
            self.ticket+=1;self.pending=(-self.ticket,requests,0)
            self.stats["cache_waves"]+=1
            return -self.ticket
        return self.pool.submit(requests)
    def consume(self,ticket,r):
        if ticket>=0:return self.pool.consume(ticket,r)
        t,requests,i=self.pending;assert t==ticket and requests[i]==r
        v=self.results.pop(r);self.stats["groups_consumed"]+=1;self.stats["candidates_consumed"]+=len(v)
        self.pending=None if i+1==len(requests) else (t,requests,i+1)
        return v
    @contextmanager
    def instrument(self):
        self.n.submit_score_wave=self.submit;self.n.consume_score_wave=self.consume
        try:
            with patch.object(ap,"prepare_candidates",self.prepare_candidates),patch.object(ap,"choose_sb",self.choose_sb):
                yield
        finally:
            self.n.submit_score_wave=self.pool.submit;self.n.consume_score_wave=self.pool.consume
    def report(self):
        assert not self.prepared and not self.results and self.pending is None
        s=self.stats
        assert s["prepared"]==s["prepared_consumed"] and s["prefetched_groups"]==s["groups_consumed"] and s["prefetched_candidates"]==s["candidates_consumed"] and s["ordinary_waves_replaced"]==s["cache_waves"]
        return dict(s,window=self.window)
