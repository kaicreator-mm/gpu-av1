"""One explicit content-adaptive motion portfolio hypothesis.
Reuse exact precomputed integer/fractional SSE; no extra motion search.
SSE is not an RD lower bound. A threshold is a tuning arm, never a quality guarantee.
"""
from contextlib import contextmanager
from schedule_portfolio import need

class Portfolio:
    def __init__(self, relative_percent=25, minimum_gap=1024):
        need(type(relative_percent) is int and 0<=relative_percent<=100
             and type(minimum_gap) is int and minimum_gap>=0,"portfolio threshold")
        self.relative=relative_percent
        self.gap=minimum_gap
        self.stats=dict(calls=0,unique=0,retained=0,pruned=0,missing=0,close=0)
    def __call__(self,vectors,scores):
        need(1<=len(vectors)<=3 and all(type(v) is tuple and len(v)==2 and all(type(x) is int for x in v) for v in vectors),"motion vector domain")
        unique=list(dict.fromkeys(vectors))
        need(unique[0]==(0,0),"zero motion first")
        nonzero=unique[1:];out=unique
        for v in nonzero:
            if v in scores:need(type(scores[v]) is int and scores[v]>=0,"motion SSE domain")
        if len(nonzero)==2:
            if any(v not in scores for v in nonzero):self.stats["missing"]+=1
            else:
                best=min(nonzero,key=lambda v:(scores[v],abs(v[0])+abs(v[1]),v))
                other=next(v for v in nonzero if v!=best)
                diff=scores[other]-scores[best]
                if diff>0 and diff>=self.gap and diff*100>=self.relative*scores[best]:
                    out=[(0,0),best]
                else:self.stats["close"]+=1
        self.stats["calls"]+=1;self.stats["unique"]+=len(unique)
        self.stats["retained"]+=len(out);self.stats["pruned"]+=len(unique)-len(out)
        return out

@contextmanager
def portfolio_scope(encoder,device):
    """Apply only to selected encoder globals and one motion-capable device.
    Existing leaf hook consumes seed/refinement SSE and owns trial order.
    """
    ap=encoder.__globals__
    need(callable(ap.get("motion_sse_portfolio")) and getattr(device,"motion_trials",False)
         and getattr(device,"d01_motion_dedup",None) is None
         and getattr(device,"motion_search_stats",None) is None,"portfolio integration scope")
    original=ap["motion_sse_portfolio"]
    policy=Portfolio()
    stats=dict(leaves=0,full_vectors=0,distinct_vectors=0,evaluated_vectors=0,nonzero_evaluated=0)
    had="motion_search_stats" in vars(device)
    old=vars(device).get("motion_search_stats")
    device.motion_search_stats=stats
    ap["motion_sse_portfolio"]=policy
    try:yield policy,stats
    finally:
        ap["motion_sse_portfolio"]=original
        if had:device.motion_search_stats=old
        else:del device.motion_search_stats
