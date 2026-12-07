"""B02 live fixed GLOBALMV numeric admission, independent of prior capture.

Diagnostic two-SB lookahead, no alternate search strategy or async runtime.
Only root NONE and mandatory coarse TX children of fixed GLOBALMV are
admitted. No TX16 refinements for the 64-root coarse-error portfolio.
"""
from contextlib import contextmanager
from unittest.mock import patch
from collections import Counter
from numeric_contract import NumericKey,Consumer,Arena
import pickle
import adaptive_partition as ap
import tx_tree as tree

class Live:
    def __init__(self,native,raw,reference,index,g,visible,prepare,limit=2):
        assert reference is not None and index>0 and native.geometry==g
        assert len(raw)==len(reference)==g[0]*g[1]*3//2 and limit==2
        self.native=native;self.raw=raw;self.reference=reference;self.index=index;self.g=g;self.visible=visible
        self.prepare=prepare;self.limit=limit;self.arena=Arena(index,index-1,14,14*65536)
        self.ready={};self.stats=Counter();self.order=[];self.consumed=[]
    def prime(self):
        w,h=self.g;src=(self.raw[:w*h],self.raw[w*h:w*h*5//4],self.raw[w*h*5//4:])
        # Reverse SB preparation without reading codec cells or a prior ledger.
        for sb in reversed(range(self.limit)):
            bx=sb%(w//64);by=sb//(w//64)
            assert self.visible is None or (by+1)*64<=self.visible
            x,y=2*bx,2*by;ord0=self.index*self.native.blocks_per_frame+sb*3
            for p,n in enumerate((64,32,32)):
                pw=w if p==0 else w//2;px=x*(32 if p==0 else 16);py=y*(32 if p==0 else 16)
                s=[v for j in range(n) for v in src[p][(py+j)*pw+px:(py+j)*pw+px+n]]
                pr=ap.reference_prediction(self.reference,self.g,p,px,py,n)
                self.add(sb,0,p,x,y,n,ord0+p,s,pr)
                if p==0:
                    for a,b,k in tree.children(2*x,2*y,64):
                        self.add(sb,1,0,a,b,k,ord0,tree.crop(s,64,(a-2*x)*16,(b-2*y)*16,k),tree.crop(pr,64,(a-2*x)*16,(b-2*y)*16,k))
        assert len(self.ready)==14
    def identity(self,s,pr,n,p,x,y,index,ordinal,zero):
        return (NumericKey.make(index,index-1,self.native.qindex,n,bytes(s),bytes(pr),bool(zero)),p,x,y,ordinal)
    def add(self,sb,trial,p,x,y,n,ordinal,s,pr):
        key=self.identity(s,pr,n,p,x,y,self.index,ordinal,True)
        c=Consumer(self.index,sb,trial,x,y,p,n,ordinal)
        assert key not in self.ready
        # Diagnostic model stores complete per-consumer prepared metadata.
        # Prevent sharing across distinct consumers in this replay, even if
        # their pixel content happens to match.
        assert key[0] not in self.arena.by_key
        h=self.arena.admit(key[0],c,65536);self.arena.begin(h)
        q=self.prepare(self.native,s,pr,n,p,x,y,self.index,ordinal,None,True)
        self.arena.publish(h,pickle.dumps(q,protocol=5))
        self.ready[key]=(h,c);self.order.append([sb,trial,p,x,y,n]);self.stats["prepared"]+=1
    def consume(self,native,s,pr,n,p,x,y,index,ordinal,prof,rd_zero=False):
        if index==self.index and native is self.native and type(pr) is not int and n in (16,32,64):
            k=self.identity(s,pr,n,p,x,y,index,ordinal,rd_zero)
            if k in self.ready:
                h,c=self.ready.pop(k);q=pickle.loads(self.arena.acquire(h,c))
                # Context and current caller metadata are not reused.
                q.update(src=s,prof=prof,rd_zero=rd_zero)
                self.arena.complete(h,c);self.arena.release(h)
                self.consumed.append([c.sb,c.trial,p,x,y,n]);self.stats["consumed"]+=1
                return q
        return self.prepare(native,s,pr,n,p,x,y,index,ordinal,prof,rd_zero)
    def close(self):
        assert not self.ready and self.stats["prepared"]==self.stats["consumed"]==14
        self.arena.close()
        return dict(**self.stats,preparation_order=self.order,consumption_order=self.consumed,peak_reserved_bytes=self.arena.peak,retired=self.arena.closed)

@contextmanager
def instrument(live):
    # Track actual deferred expansion. Coarse candidate must exist before
    # refinement_shapes is invoked; do not predict shape using future data.
    refine=tree.refinement_shapes
    def observed(c):
        assert len(c["tree_parts"])==4 and all(n==32 for _,_,n,_ in c["tree_parts"])
        out=refine(c);live.stats["coarse_decisions"]+=1;live.stats["deferred_refinements"]+=len(out)
        return out
    live.prime()
    with patch.object(ap,"prepare_candidates",live.consume),patch.object(tree,"refinement_shapes",observed):
        yield
