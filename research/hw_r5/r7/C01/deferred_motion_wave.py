"""Split enqueue/collect for the existing resident-motion ScoreWave.
One causal wave, one provider-owned outstanding ticket; no new scheduler.
Caller retains existing FrameEpoch admission/publication and provider drain.
"""
from time import perf_counter_ns
from score_scheduler import ScoreWave, Dispatch, GPU_RESIDENT, need

class DeferredMotionWave(ScoreWave):
    def __init__(self, scan_for, validate, resident, motion_prepare, enqueue, collect):
        super().__init__("cuda_frontier",scan_for,validate,resident=resident,motion_prepare=motion_prepare)
        need(callable(enqueue) and callable(collect),"deferred provider contract")
        self.enqueue=enqueue;self.collect=collect
        self.inflight=None
        self.enqueue_ns=self.collect_ns=0
        self.enqueued=self.collected=0

    def submit(self, requests):
        try:
            need(self.state=="ready" and self.inflight is None,"wave credit exhausted")
            start=perf_counter_ns()
            packed=self.motion_prepare(requests,self.scan_for,self.validate,self.resident)
            self.plan_ns+=perf_counter_ns()-start;self.pack_count+=1
            self.generation+=1;self.state="running"
            # Provider owns CUDA events and scratch, and must drain even if
            # enqueue fails after partially submitting. Poison is not release.
            start=perf_counter_ns()
            ticket=self.enqueue(Dispatch(GPU_RESIDENT,requests,packed))
            self.enqueue_ns+=perf_counter_ns()-start
            need(ticket is not None,"missing provider ticket")
            self.inflight=(requests,ticket)
            self.enqueued+=1
            return self.generation
        except BaseException:
            self.poison();raise

    def consume(self, token, request):
        try:
            if self.state=="running":
                need(self.inflight is not None and token==self.generation,"deferred token")
                requests,ticket=self.inflight
                need(request is requests[0],"first consume order/identity")
                start=perf_counter_ns()
                values=self.collect(ticket)
                self.collect_ns+=perf_counter_ns()-start
                need(len(values)==len(requests),"score group count")
                for r,group in zip(requests,values):
                    need(len(group)==len(r.vectors),"score result count")
                    for v in group:
                        need(v["ordinal"]==r.ordinal and v["status"] in ("OK","NONCONFORMING_ARITHMETIC"),"score result identity/status")
                        if v["status"]=="OK":
                            need(len(v["recon"])==r.size*r.size and type(v["sse"]) is int and 0<=v["sse"]<=r.size*r.size*65025,"score result shape")
                self.pending=tuple(zip(requests,values));self.next_index=0
                self.inflight=None;self.state="complete";self.collected+=1
                self.waves+=1;self.groups+=len(requests)
                self.candidates+=sum(len(r.vectors) for r in requests)
                self.peak_groups=max(self.peak_groups,len(requests))
                k=GPU_RESIDENT.id;self.dispatches[k]=self.dispatches.get(k,0)+1
            return super().consume(token,request)
        except BaseException:
            self.poison();raise

    def execute(self,requests,dispatch):
        raise RuntimeError("deferred wave requires explicit provider submit/collect")

    def report(self):
        r=super().report()
        r.update(enqueued=self.enqueued,collected=self.collected,
                 enqueue_ns=self.enqueue_ns,collect_ns=self.collect_ns,
                 outstanding=self.inflight is not None,
                 scope="host enqueue/collect counters, not physical overlap")
        return r
