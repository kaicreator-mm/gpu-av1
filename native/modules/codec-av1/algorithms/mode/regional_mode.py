"""Bounded regional mode shortlist. CPU reference, no scheduler or syntax ownership."""
from collections import Counter
import struct

ZERO=(0,0)
BUDGETS=(2,4,8,16)
def need(ok,message):
    if not ok:raise ValueError(message)

class MotionPool:
    """B02 integer/half top4+zero bytes. Vectors in AV1 eighth-pel y,x."""
    def __init__(self,wire,w,h):
        need(w==640 and h==384,"scoped geometry")
        n=w*h//256
        need(len(wire)==n*140,"B02 extent")
        self.w,self.h=w,h
        self.ints=tuple(struct.iter_unpack("<Iii",wire[:n*60]))
        self.halves=tuple(struct.iter_unpack("<IIii",wire[n*60:]))
        for k in range(n):
            need(self.ints[k*5+4][1:]==ZERO and self.halves[k*5+4][2:]==ZERO,"missing zero")
    def region(self,x,y,size,legal):
        need(size in (32,64) and x>=0 and y>=0 and x*32+size<=self.w and y*32+size<=self.h,"region extent")
        pool=[ZERO]
        for half,rows in ((False,self.ints),(True,self.halves)):
            counts=Counter()
            for by in range(y*2,y*2+size//16):
                for bx in range(x*2,x*2+size//16):
                    k=by*(self.w//16)+bx
                    for z in rows[5*k:5*k+4]:
                        if z[0]==0xffffffff:continue
                        dx,dy=z[-2:]
                        factor=4 if half else 8
                        v=(dy*factor,dx*factor)
                        if v!=ZERO and legal(v,x,y,size,(self.w,self.h),16,half):counts[v]+=1
            for v in sorted(counts,key=lambda v:(-counts[v],abs(v[0])+abs(v[1]),v))[:4]:
                if v not in pool:pool.append(v)
        need(len(pool)<=9,"pool cap")
        return tuple(pool)

def rank(pool,cheap,budget,*,reference_ready):
    """Keep zero and cheap top-K alternatives; evaluator must be closed-loop."""
    need(reference_ready is True,"uncommitted reference")
    need(budget in BUDGETS and pool and pool[0]==ZERO and len(set(pool))==len(pool)<=16,"pool/budget")
    scores={v:cheap(v) for v in pool}
    need(all(type(s) is int and s>=0 for s in scores.values()),"invalid cheap score")
    ordered=tuple(sorted(pool[1:],key=lambda v:(scores[v],abs(v[0])+abs(v[1]),v)))
    return (ZERO,)+ordered[:budget-1],scores

def compare(pool,ordered,evaluate,*,reference_ready):
    """Actual full-pool evaluator, not a cheap-score surrogate.
    One full evaluation per admitted alternative; no default selection.
    """
    need(reference_ready is True and set(pool)==set(ordered) and ordered[0]==ZERO,"full order")
    results={v:evaluate(v) for v in pool}
    for v,(cost,bits,sse,chosen) in results.items():
        import math
        need(all(math.isfinite(x) and x>=0 for x in (cost,bits,sse)) and chosen in (ZERO,v),"bad RD result")
    def key(v):return (*results[v][:3],results[v][3],v)
    best=min(pool,key=key)
    rows=[]
    for k in BUDGETS:
        subset=ordered[:k]
        win=min(subset,key=key)
        rows.append(dict(k=k,evaluated=len(subset),pool=len(pool),
                         recall=best in subset,decision_equal=results[win]==results[best],
                         rd_regret=results[win][0]-results[best][0]))
    return rows,results,best
