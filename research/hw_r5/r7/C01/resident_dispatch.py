"""Opt-in resident score provider using the existing AdaptiveGPU allocations.
No new context, streams, staging buffers or scheduler. Existing ordered IO
may be installed first; actual hardware overlap needs a ready CPU consumer.
"""
from time import perf_counter_ns
from driver import U
from motion_frontier import MOTION
from score_scheduler import GPU_RESIDENT,need
from deferred_motion_wave import DeferredMotionWave

class ResidentDispatch:
    def __init__(self,gpu,*,prepared=False,correlation=False):
        self.gpu=gpu
        self.pending=None
        need(gpu.motion_trials and gpu.mixed_enabled and gpu.source_frame is not None
             and gpu.stream is not None and gpu.done is not None and gpu.stage_ns is None
             and not gpu.closed and not gpu.failed,"deferred resident scope")
        need(type(prepared) is bool,"explicit prepared launch")
        need(type(correlation) is bool,'explicit correlation')
        self.overlap=None
        if correlation:
            from overlap_witness import OverlapWitness
            self.overlap=OverlapWitness(gpu.d,gpu.stream)
        self.prepared=None
        if prepared:
            from prepared_resident import PreparedResident
            self.prepared=PreparedResident(gpu)
    def poison(self):
        self.gpu.failed=True
        self.gpu.transaction.poison()
    def enqueue(self,batch):
        g=self.gpu
        try:
            need(not g.closed and not g.failed and self.pending is None
                 and batch.implementation==GPU_RESIDENT,"provider credit")
            requests=batch.requests;raw,length,tickets=batch.packed
            first=tuple(t.request for t in tickets if t.local==0)
            need(len(first)==len(requests) and all(a is b for a,b in zip(first,requests)),"prepared identity")
            need(all(r.qindex==g.qindex and 0<=r.ordinal<g.native.max_frames*g.native.blocks_per_frame for r in requests),"quantizer/ordinal")
            sizes=[t.request.size for t in tickets];count=len(tickets)
            variant,kernel=g._score_variant(MOTION,g.resident_kernel,sizes)
            tx=g.transaction.begin(variant,raw,length,len(requests),count)
            token=object()
            self.pending=(token,tx,batch,variant,sizes,perf_counter_ns())
            d=g.d
            d.upload(g.ps[0],raw);d.memset(g.ps[1],255,length)
            if self.overlap is not None:self.overlap.mark_start(token)
            if self.prepared is None:d.invoke(kernel,count,variant.block,[*g.ps,U(count),g.source_ptr],g.stream)
            else:self.prepared.invoke(kernel,count,variant.block)
            if self.overlap is not None:self.overlap.mark_end(token)
            d.record(g.done,g.stream)
            return token
        except BaseException:
            self.poison();raise
    def collect(self,token):
        g=self.gpu
        try:
            need(not g.closed and not g.failed and self.pending is not None
                 and self.pending[0] is token,"provider token")
            _,tx,batch,variant,sizes,start=self.pending
            raw,length,tickets=batch.packed;requests=batch.requests
            g.d.event_sync(g.done)
            if self.overlap is not None:self.overlap.retire(token)
            data=g.d.download(g.ps[1],length)
            out=g.decode_frontier(requests,batch.packed,data)
            # Inherited decoder validates tickets, status and shape before
            # transaction completion; no release based merely on submission.
            g.transaction.complete(tx,data)
            g.source_frame.completed(requests)
            m=g.metrics;count=len(tickets)
            for k,v in (("batches",1),("ac",count),("compact_batches",1),("compact_ac",count),
                ("frontier_batches",1),("frontier_groups",len(requests)),("frontier_ac",count),
                ("frontier_saved_launches",len(requests)-1),("upload_bytes",len(raw)),("download_bytes",length)):
                m[k]+=v
            g._count_small(variant,sizes)
            m["wall_ms"]+=(perf_counter_ns()-start)/1e6
            self.pending=None
            return tuple(out)
        except BaseException:
            self.poison();raise

def bind_deferred(gpu,*,hybrid=False,prepared=False,correlation=False):
    """Call before RollingWaveBinding installs its own wrappers.
    Existing FrameEpoch admission and consume identity retained.
    """
    old=gpu.wave
    need(old.state=="ready" and old.generation==0 and old.motion_prepare is not None and old.resident is not None
         and old.observations is None,"deferred binding before first wave")
    need(type(hybrid) is bool,'explicit hybrid policy')
    need(type(correlation) is bool and (not correlation or hybrid),'correlation requires mixed CPU/GPU policy')
    provider=ResidentDispatch(gpu,prepared=prepared,correlation=correlation)
    resident_provider=provider
    wave_type=DeferredMotionWave
    if hybrid:
        from hybrid_dispatch import HybridDispatch
        provider=HybridDispatch(gpu,old.motion_prepare,old.scan_for,old.validate,resident_provider=provider)
        class HybridWave(DeferredMotionWave):
            def report(self):
                result=super().report();h=provider.report()
                result['logical_resident_waves']=result['dispatches']
                result['dispatches']={GPU_RESIDENT.id:h['gpu_only']+h['mixed']}
                result['hybrid']=h
                if resident_provider.overlap is not None:result['overlap_witness']=resident_provider.overlap.report()
                return result
        wave_type=HybridWave
    if prepared:
        parent_type=wave_type
        class PreparedWave(parent_type):
            def report(self):
                r=super().report();r["prepared_launch"]=resident_provider.prepared.report();return r
        wave_type=PreparedWave
    wave=wave_type(old.scan_for,old.validate,old.resident,old.motion_prepare,provider.enqueue,provider.collect)
    gpu.wave=wave
    def submit(requests):
        try:
            need(not gpu.closed and not gpu.failed,"score scheduler unavailable")
            need(all(r.qindex==gpu.qindex and 0<=r.ordinal<gpu.native.max_frames*gpu.native.blocks_per_frame for r in requests),"frontier quantizer/ordinal")
            gpu.epoch.admit(requests)
            return wave.submit(requests)
        except BaseException:
            wave.poison();provider.poison();raise
    def consume(token,request):
        try:
            need(not gpu.closed and not gpu.failed,"score scheduler unavailable")
            return wave.consume(token,request)
        except BaseException:
            provider.poison();raise
    gpu.submit_score_wave=submit;gpu.consume_score_wave=consume
    return provider
