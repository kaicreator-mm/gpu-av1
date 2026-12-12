"""Opt-in R8 group fill on the inherited resident execution path.

One active SB window, one existing provider transaction. Logical consumption
remains in the codec; physical accounting belongs to the existing wave.
The R7 leaf-local DC overlap wrapper is intentionally not installed: contextual
profiles do not exist yet at lookahead preparation time. Preserve native cost.
"""
from contextlib import contextmanager,ExitStack
from unittest.mock import patch
from time import perf_counter_ns
from schedule_portfolio import need
from score_scheduler import Dispatch,GPU_RESIDENT
from resident_dispatch import ResidentDispatch
from inter_lookahead import Lookahead

class ResidentLookahead:
    def __init__(self,encoder,gpu,owner,binding,provider):
        self.g=gpu;self.o=owner;self.binding=binding;self.provider=provider
        self.w=gpu.wave;self.active=None;self.failed=False
        need(isinstance(provider,ResidentDispatch) and provider.gpu is gpu
             and binding.device is gpu and binding.owner is owner
             and binding.pending is None and self.w.state=="ready"
             and self.w.generation==0 and self.w.inflight is None
             and self.w.enqueue==provider.enqueue and self.w.collect==provider.collect
             and gpu.epoch.owner is owner and self.w.resident is gpu.source_frame
             and gpu.source_frame is not None,"resident lookahead composition")
        import ac_wire
        need(self.w.validate is ac_wire.validate_coeff and encoder.__globals__["ac"] is ac_wire,
             "active native cost validation identity")
        self.look=Lookahead(encoder,gpu,gpu.source_frame,self.dispatch,self.epoch,group_fill=True)
        self.stats=dict(aggregated_windows=0,aggregated_batches=0,aggregated_groups=0,
                        aggregated_candidates=0,logical_waves=0,avoided_submissions=0)
    def epoch(self,index):
        p=self.o.active
        need(self.active is p and p is not None and not p.key and p.index==index
             and self.g.epoch.active==(index,p.selected_index),"rolling selected reference epoch")
        return p.selected_index
    def poison(self):
        self.failed=True;self.binding.failed=True;self.w.poison();self.provider.poison()
    def dispatch(self,b):
        g=self.g;w=self.w
        try:
            need(not self.failed and self.active is self.o.active and self.active is not None
                 and not self.o.failed and not g.failed and not g.closed and w.state=="ready"
                 and w.inflight is None and self.provider.pending is None
                 and g.transaction.state=="ready","aggregate provider credit")
            index=self.active.index;epoch=self.epoch(index)
            rs=b.requests
            need(all((r.frame,r.reference_epoch)==(index,epoch) for r in rs),"aggregate selected epoch")
            g.epoch.admit(rs)
            w.generation+=1;w.state="running"
            start=perf_counter_ns()
            token=self.provider.enqueue(Dispatch(GPU_RESIDENT,rs,b.packed))
            w.enqueue_ns+=perf_counter_ns()-start;w.enqueued+=1
            start=perf_counter_ns()
            values=self.provider.collect(token)
            w.collect_ns+=perf_counter_ns()-start
            need(len(values)==len(rs) and self.provider.pending is None
                 and g.transaction.state=="ready","aggregate retirement")
            for r,items in zip(rs,values,strict=True):
                need(len(items)==len(r.vectors),"aggregate group count")
                for v in items:
                    need(v["ordinal"]==r.ordinal and v["status"] in ("OK","NONCONFORMING_ARITHMETIC"),"aggregate result identity")
                    if v["status"]=="OK":
                        need(len(v["recon"])==r.size*r.size and type(v["sse"]) is int
                             and 0<=v["sse"]<=r.size*r.size*65025,"aggregate result shape")
            w.collected+=1;w.waves+=1;w.groups+=len(rs);c=sum(len(r.vectors) for r in rs);w.candidates+=c
            w.pack_count+=1;w.peak_groups=max(w.peak_groups,len(rs))
            w.dispatches[GPU_RESIDENT.id]=w.dispatches.get(GPU_RESIDENT.id,0)+1
            w.state="ready"
            self.stats["aggregated_batches"]+=1;self.stats["aggregated_groups"]+=len(rs)
            self.stats["aggregated_candidates"]+=c
            return values
        except BaseException:self.poison();raise
    def choose(self,src,out,cells,g,bx,by,index,native,reference=None,rd_zero=False,search_raw=None,radius=16,half=False,tx_select=False,intra_tx=False,visible_height=None):
        args=(src,out,cells,g,bx,by,index,native,reference,rd_zero,search_raw,radius,half,tx_select,intra_tx,visible_height)
        try:
            need(not self.failed and self.active is None and self.binding.pending is None
                 and self.w.state=="ready" and native is self.g,"lookahead SB credit")
            if reference is None:return self.look.orig_choose(*args)
            p=self.o.active
            need(p is not None and not p.key and p.index==index and reference is p.reference
                 and self.g.source_frame.pixels is search_raw and self.g.source_frame.frame==index,"lookahead source/reference ownership")
            self.active=p
            before=dict(self.look.stats);old_groups=self.stats["aggregated_groups"];old_batches=self.stats["aggregated_batches"]
            result=self.look.choose(*args)
            s=self.look.stats;logical=s["logical_waves"]-before["logical_waves"]
            groups=s["groups"]-before["groups"];batches=s["physical_batches"]-before["physical_batches"]
            need(s["consumed_waves"]-before["consumed_waves"]==logical
                 and self.stats["aggregated_groups"]-old_groups==groups
                 and self.stats["aggregated_batches"]-old_batches==batches
                 and self.provider.pending is None and self.w.state=="ready"
                 and self.g.transaction.state=="ready" and self.o.active is p,"SB numeric retirement")
            # Rolling binding counts logical consumers, epoch/wave count actual groups.
            self.w.plan_ns+=s['pack_ns']-before['pack_ns']
            self.binding.waves+=logical;self.binding.groups+=groups
            self.binding.remapped+=groups if p.selected_index!=index-1 else 0
            self.stats["aggregated_windows"]+=1;self.stats["logical_waves"]+=logical
            self.stats["avoided_submissions"]+=logical-batches
            self.active=None
            return result
        except BaseException:self.poison();raise
    def finish(self):
        need(not self.failed and self.active is None and self.provider.pending is None
             and self.binding.pending is None and self.w.state=="ready"
             and self.w.enqueued==self.w.collected==self.w.waves,"aggregate session retirement")
        s=self.look.finish()
        need(self.stats["aggregated_batches"]==s["physical_batches"]
             and self.stats["aggregated_groups"]==s["groups"]
             and self.stats["aggregated_candidates"]==s["candidates"],"aggregate session accounting")
        return dict(self.stats,lookahead=s,scope="actual resident provider integration; no leaf-local DC overlap wrapper")

@contextmanager
def resident_scope(*,packed_pin):
    """Compose the same prepared resident/ordered IO/child motion and native cost.

    Caller owns actual resource authority, exact asset pins and invocation.
    No context is created by this scope. No automatic fallback or dispatch.
    """
    import candidate_scope as cs
    import wide_persistent as wp
    import wide_frontier_binding as wb
    base_bind=cs.bind_deferred;base_stream=wp.encode_stream
    owned={}
    def bind(gpu,**kw):
        need(not owned and kw=={"hybrid":False,"prepared":True},"resident-only prepared route")
        provider=base_bind(gpu,**kw)
        owned["gpu"]=gpu;owned["provider"]=provider
        return provider
    with cs.candidate_scope(double_io=False,deferred=True,hybrid=False,prepared=True,
                            queued_result=True,packed_pin=packed_pin,correlation=False,
                            anchor_cost=False,child_motion=True,anchor_correlation=False):
        base_binding=wb.RollingWaveBinding
        class Binding(base_binding):
            def __init__(self,device,owner):
                super().__init__(device,owner)
                need(owned.get("gpu") is device and "binding" not in owned,"binding owner")
                owned["binding"]=self
        def stream(*args,**kw):
            need(kw["native"] is kw["device"] is owned.get("gpu") and "binding" in owned,
                 "resident stream identity")
            encoder=kw["encode_frame"]
            provider=ResidentLookahead(encoder,kw["device"],kw["owner"],owned["binding"],owned["provider"])
            with patch.dict(encoder.__globals__,{"choose_sb":provider.choose}):
                receipt=base_stream(*args,**kw)
            receipt["r8_resident_lookahead"]=provider.finish()
            return receipt
        with ExitStack() as st:
            st.enter_context(patch.object(cs,"bind_deferred",bind))
            st.enter_context(patch.object(wb,"RollingWaveBinding",Binding))
            st.enter_context(patch.object(wp,"encode_stream",stream))
            yield
