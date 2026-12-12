"""Sampled CPU/GPU command-interval correlation, not SM occupancy.

Two context-owned events reused only after the existing done fence. No
poll loop or additional synchronization. Sample at most one mixed wave
per 64. Positive proof requires the start event complete before CPU
work and the end event still incomplete after CPU work.
"""
import ctypes as C
import math
from driver import V,I,F,ApiError
from schedule_portfolio import need

def query_event():
    fn=C.CDLL("libcuda.so.1").cuEventQuery
    fn.argtypes=[V];fn.restype=I
    def query(event):
        rc=fn(event)
        if rc==0:return True
        if rc==600:return False
        raise ApiError(f"cuEventQuery={rc}")
    return query

class OverlapWitness:
    def __init__(self,device,stream,query=None,*,stride=64):
        need(type(stride) is int and stride>=64 and not device.closed,"correlation scope")
        self.d=device;self.stream=stream;self.query=query if query is not None else query_event()
        self.start=device.event();self.end=device.event()
        need(self.start is not self.end,"correlation event identity")
        self.stride=stride;self.active=None;self.phase="ready";self.before=None
        self.stats=dict(mixed_waves=0,sampled=0,retired=0,bracketed_cpu_waves=0,bracketed_cpu_ns=0,
                        cpu_before_start=0,already_complete=0,completion_during_or_before_after_query=0,
                        observed_cpu_ns=0,device_bracket_ms=0.0)
    def arm(self):
        need(self.phase=="ready" and self.active is None,"correlation reuse")
        i=self.stats["mixed_waves"];self.stats["mixed_waves"]+=1
        if i%self.stride==0:self.phase="armed";return True
        return False
    def mark_start(self,token):
        if self.phase!="armed":return
        need(token is not None and not self.d.closed,"correlation start")
        self.active=token;self.d.record(self.start,self.stream);self.phase="started"
    def mark_end(self,token):
        if self.phase=="ready":return
        need(self.phase=="started" and self.active is token,"correlation end")
        self.d.record(self.end,self.stream);self.phase="recorded";self.stats["sampled"]+=1
    def before_cpu(self,token):
        if self.phase=="ready":return
        need(self.phase=="recorded" and self.active is token,"correlation CPU start")
        started=self.query(self.start);ended=self.query(self.end)
        self.before=(started,ended);self.phase="cpu"
    def after_cpu(self,token,elapsed):
        if self.phase=="ready":return
        need(self.phase=="cpu" and self.active is token and type(elapsed) is int and elapsed>=0,"correlation CPU end")
        ended_after=self.query(self.end)
        started,ended=self.before
        need(not ended or ended_after,"correlation event regression")
        self.stats["observed_cpu_ns"]+=elapsed
        if ended:self.stats["already_complete"]+=1
        elif not started:self.stats["cpu_before_start"]+=1
        elif ended_after:self.stats["completion_during_or_before_after_query"]+=1
        else:
            self.stats["bracketed_cpu_waves"]+=1;self.stats["bracketed_cpu_ns"]+=elapsed
        self.phase="observed"
    def retire(self,token):
        if self.phase=="ready":return
        need(self.phase=="observed" and self.active is token and self.query(self.end),"correlation retirement after done")
        ms=F();self.d.elapsed(C.byref(ms),self.start,self.end)
        need(math.isfinite(ms.value) and ms.value>=0,"correlation interval")
        self.stats["device_bracket_ms"]+=ms.value;self.stats["retired"]+=1
        self.active=None;self.before=None;self.phase="ready"
    def report(self):
        need(self.phase=="ready" and self.stats["sampled"]==self.stats["retired"],"correlation complete")
        return dict(self.stats,stride=self.stride,event_handles=2,
            scope="CPU interval enclosed by completed pre-kernel and incomplete post-kernel stream markers; includes launch/scheduling gaps, not SM occupancy or exact kernel activity")
