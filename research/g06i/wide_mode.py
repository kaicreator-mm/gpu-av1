"""Opt-in real codec integration of mandatory fixed-root/split/coarse AC.

The existing exact CUDA kernel is reused; larger batch admission is
separate from the historical single-leaf scheduler. Cache lifetime is
one four-SB inter window. No asynchronous GPU overlap claim.
"""
from contextlib import contextmanager
from unittest.mock import patch
from collections import Counter
import sys
from pathlib import Path
import adaptive_partition as ap
import tx_tree as tree
from candidate_frontier import Request
from wide_frontier import pack_wide,MAX_GROUPS
from adaptive_gpu import AdaptiveGPU
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"hw_r3"))
from cross_sb import Cross

class Pool:
    def __init__(self,native):
        self.n=native;self.submit=native.submit_score_wave;self.consume=native.consume_score_wave
    def wide(self,waves):
        n=self.n
        try:
            ap.ac.need(not n.failed and not n.closed and n.wave.state=="ready" and n.transaction.state=="ready","wide state")
            req,packed=pack_wide(waves,n.geometry);n.epoch.admit(req)
            return req,n._score_frontier(req,packed,wide=True)
        except BaseException:
            n.failed=True;n.transaction.poison();raise

class Mandatory(Cross):
    def prime(self,src,g,index,reference,first,visible):
        assert not self.prepared and not self.results and self.pending is None
        w,h=g;waves=[];total=w//64*(h//64)
        async_pool=getattr(self.pool,"async_pool",None)
        chunk=[];groups=0
        def accept(req,results):
            assert len(req)==len(results)
            for r,v in zip(req,results):
                assert r not in self.results
                self.results[r]=v;self.stats["prefetched_groups"]+=1;self.stats["prefetched_candidates"]+=len(v)
        def dispatch():
            self.stats["cross_batches"]+=1;self.stats["ordinary_waves_replaced"]+=len(chunk)
            if async_pool:
                for req,results in async_pool.submit(tuple(chunk)):accept(req,results)
            else:accept(*self.pool.wide(tuple(chunk)))
        def enqueue(wave):
            nonlocal chunk,groups
            if groups+len(wave)>MAX_GROUPS:
                dispatch();chunk=[];groups=0
            chunk.append(wave);groups+=len(wave)
        def prep(s,pr,n,p,x,y,ordinal,trial,rootxy=None,child=()):
            if async_pool:async_pool.prep_started()
            q=self.prepare(self.n,s,pr,n,p,x,y,index,ordinal,None,True)
            k=self.key(s,pr,n,p,x,y,index,ordinal,True)
            self.prepared.setdefault(k,[]).append(q);self.stats["prepared"]+=1
            if not q["vectors"]:return None
            a,b=rootxy if rootxy is not None else (x,y)
            return Request(index,a,b,p,ordinal,n,self.n.qindex,bytes(s),bytes(pr),tuple(tuple(v) for v in q["vectors"]),trial=trial,reference_epoch=index-1,child=child)
        def append(rs):
            rs=tuple(r for r in rs if r is not None)
            if rs:
                if async_pool:enqueue(rs)
                else:waves.append(rs)
        for sb in range(first,min(first+self.window,total)):
            bx,by=sb%(w//64),sb//(w//64);x,y=2*bx,2*by
            ordinal=index*self.n.blocks_per_frame+sb*3
            leaves=[(x,y,64)]
            if visible is None or (by+1)*64<=visible:leaves.extend((x+i,y+j,32) for j in range(2) for i in range(2))
            for u,v,root in leaves:
                ready=[];samples=prediction=None
                trial=(root,(0,0))
                for p,n in enumerate((root,root//2,root//2)):
                    pw=w if p==0 else w//2;px=u*(32 if p==0 else 16);py=v*(32 if p==0 else 16)
                    s=[z for j in range(n) for z in src[p][(py+j)*pw+px:(py+j)*pw+px+n]]
                    pr=ap.reference_prediction(reference,g,p,px,py,n)
                    ready.append(prep(s,pr,n,p,u,v,ordinal+p,trial))
                    if p==0:samples,prediction=s,pr
                append(ready)
                # The coarse split shape is always evaluated first.
                # Refinements are intentionally not predicted.
                child_ready=[]
                for a,b,n in tree.children(2*u,2*v,root):
                    s=tree.crop(samples,root,(a-2*u)*16,(b-2*v)*16,n)
                    pr=tree.crop(prediction,root,(a-2*u)*16,(b-2*v)*16,n)
                    child_ready.append(prep(s,pr,n,0,a,b,ordinal,(trial,(None,)*4),(2*u,2*v),(a-2*u,b-2*v,root)))
                    # Original tree batches in groups of three leaves,
                    # including empty-vector leaves.
                    if len(child_ready)==3:append(child_ready);child_ready=[]
                append(child_ready)
        self.stats["windows"]+=1
        self.stats["peak_prepared"]=max(self.stats["peak_prepared"],sum(map(len,self.prepared.values())))
        assert sum(map(len,self.prepared.values()))<=140
        for wave in waves:enqueue(wave)
        if chunk:dispatch()
        if async_pool:
            for req,results in async_pool.drain():accept(req,results)
            async_pool.require_drained()
        self.stats["peak_results"]=max(self.stats["peak_results"],len(self.results))
    def prepare_candidates(self,native,s,pr,n,p,x,y,index,ordinal,prof,rd_zero=False):
        if native is self.n and type(pr) is not int:
            k=self.key(s,pr,n,p,x,y,index,ordinal,rd_zero)
            if k in self.prepared:
                values=self.prepared[k];q=values.pop(0)
                if not values:del self.prepared[k]
                self.stats["prepared_consumed"]+=1
                return dict(q,src=s,prof=prof,rd_zero=rd_zero)
        return self.prepare(native,s,pr,n,p,x,y,index,ordinal,prof,rd_zero)

class WideGPU(AdaptiveGPU):
    async_enabled=False
    def __init__(self,cubin,native):
        super().__init__(cubin,native,wide_fixed=True)
        try:
            pool=Pool(self)
            if self.async_enabled:
                from async_frontier import AsyncFrontier
                self.async_frontier=AsyncFrontier(self);pool.async_pool=self.async_frontier
            self.cross=Mandatory(self,pool,4)
            self.cross_scope=self.cross.instrument();self.cross_scope.__enter__()
        except BaseException as exc:
            self.failed=True;self.close(exc)
    def close(self,primary=None):
        if "cross_scope" in self.__dict__:
            try:
                self.cross_scope.__exit__(None,None,None)
                if primary is None:self.metrics["wide_lookahead"]=self.cross.report()
            except BaseException as exc:
                if primary is None:primary=exc
            del self.cross_scope
        pool=self.__dict__.get("async_frontier")
        if pool:
            try:
                if primary is None:pool.require_drained()
            except BaseException as exc:primary=exc
            if primary is not None:pool.poison()
        try:
            result=super().close(primary)
        finally:
            if pool:async_report=pool.report(self.d.context_destroyed)
        if pool:
            result["async_frontier"]=async_report
            result["wall_ms_scope"]="ordinary synchronous backend spans only; async submit/wait and decode spans separately reported"
            result["device_bytes"]+=pool.extra_bytes
            result["scratch_bytes"]=pool.scratch
            result["device_plus_scratch"]=result["device_bytes"]+pool.scratch
            ap.ac.need(result["device_plus_scratch"]<=134217728,"async final cap")
        return result

class AsyncWideGPU(WideGPU):
    async_enabled=True

@contextmanager
def wide_mode(enabled,a):
    if not enabled:
        ap.ac.need(not getattr(a,"async_wide",False),"async requires wide fixed")
        yield;return
    ap.ac.need(a.gpu and a.gpu_motion and a.gpu_fractional and a.tx_search=="coarse-error" and a.motion_search=="sse-best","wide explicit fixed strategy")
    import adaptive_gpu
    with patch.object(adaptive_gpu,"AdaptiveGPU",AsyncWideGPU if getattr(a,"async_wide",False) else WideGPU):yield
