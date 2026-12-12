"""Move independent DC cost evaluation into existing resident GPU wait.

Only selected private encoder globals are patched inside encode_stream,
after native cost binding. No new context/stream/worker/algorithm.
"""
from contextlib import contextmanager,ExitStack
from unittest.mock import patch
from time import perf_counter_ns
import ctypes as C
import math
from driver import V,I,F,ApiError
from schedule_portfolio import need

class AnchorCostOverlap:
    def __init__(self,encoder,device,*,correlation=False,query=None):
        self.ap=encoder.__globals__;self.g=device;self.d=device.d
        self.prepare=self.ap["prepare_candidates"];self.rows=self.ap["tx_rows"];self.leaf=self.ap["leaf"]
        self.wait=self.d.event_sync;self.pending=None;self.cache={};self.active=False
        self.stats=dict(waves=0,prepared=0,reused=0,cpu_ns=0,peak_cache=0)
        need(device.motion_trials and device.stage_ns is None and device.source_frame is not None,"overlap route")
        self.marker=None;self.sample=None;self.correlation=correlation
        if correlation:
            self.invoke=self.d.invoke;self.marker=self.d.event()
            if query is None:
                fn=C.CDLL("libcuda.so.1").cuEventQuery;fn.argtypes=[V];fn.restype=I
                def query(event):
                    rc=fn(event)
                    if rc==0:return True
                    if rc==600:return False
                    raise ApiError(f"cuEventQuery={rc}")
            self.query=query
            self.stats.update(samples=0,bracketed_first_costs=0,bracketed_first_cost_ns=0,already_done=0,marker_not_ready=0,ambiguous=0,bracket_ms=0.0)
    def invoke_sample(self,kernel,count,block,args,stream=None):
        g=self.g
        if self.active and self.pending and g.transaction.state=="in_flight":
            from motion_frontier import MOTION
            if g.transaction.active[1]==MOTION.id and self.stats["waves"]%64==0:
                need(self.sample is None and stream is g.stream,"overlap marker ownership")
                self.sample=g.transaction.active;self.d.record(self.marker,stream)
        return self.invoke(kernel,count,block,args,stream)
    def collect_prepared(self,*args,**kw):
        need(self.active and self.pending is not None,"anchor leaf ownership")
        a=self.prepare(*args,**kw)
        need(len(self.pending)<9,"anchor prepared bound")
        self.pending.append(a)
        return a
    def run_leaf(self,*args,**kw):
        need(not self.active and not self.cache,"anchor leaf credit")
        self.active=True;self.pending=[]
        try:
            result=self.leaf(*args,**kw)
            need(not self.cache,"unconsumed anchor cost")
            return result
        finally:
            self.pending=None;self.cache.clear();self.active=False
    @staticmethod
    def arguments(a):
        return (a["anchor"],a["p"],a["x"],a["y"],a["index"],a["prof"])
    def before_wait(self,event):
        g=self.g
        if event is g.done and self.active and self.pending and not self.cache and g.transaction.state=="in_flight":
            from motion_frontier import MOTION
            if g.transaction.active[1]==MOTION.id:
                start=perf_counter_ns()
                sample=self.sample is not None
                if sample:
                    need(self.sample==g.transaction.active,'overlap marker token')
                    started=self.query(self.marker);ended=self.query(g.done)
                for i,a in enumerate(self.pending):
                    args=self.arguments(a);v=args[0]
                    need(id(v) not in self.cache and a["base"]["status"]=="OK" and a["base"]["sse"]==a["err"],"anchor immutable identity")
                    t=perf_counter_ns() if sample and i==0 else None
                    self.cache[id(v)]=(args,self.rows(*args))
                    if t is not None:
                        duration=perf_counter_ns()-t;after=self.query(g.done)
                        need(not ended or after,"event completion regression")
                        if ended:self.stats["already_done"]+=1
                        elif not started:self.stats["marker_not_ready"]+=1
                        elif after:self.stats["ambiguous"]+=1
                        else:
                            self.stats["bracketed_first_costs"]+=1;self.stats["bracketed_first_cost_ns"]+=duration
                self.stats["cpu_ns"]+=perf_counter_ns()-start
                self.stats["waves"]+=1;self.stats["prepared"]+=len(self.cache)
                self.stats["peak_cache"]=max(self.stats["peak_cache"],len(self.cache))
        result=self.wait(event)
        if self.sample is not None and event is g.done:
            need(self.sample==g.transaction.active and self.query(g.done),'overlap marker retirement')
            ms=F();self.d.elapsed(C.byref(ms),self.marker,g.done)
            need(math.isfinite(ms.value) and ms.value>=0,'overlap marker interval')
            self.stats['bracket_ms']+=ms.value;self.stats['samples']+=1;self.sample=None
        return result
    def consume_rows(self,v,p,x,y,index,prof):
        args=(v,p,x,y,index,prof)
        entry=self.cache.get(id(v))
        if entry is None:return self.rows(*args)
        expected,value=entry
        need(v is expected[0] and args[1:5]==expected[1:5] and prof is expected[5],"anchor cost identity")
        del self.cache[id(v)];self.stats["reused"]+=1
        return value
    @contextmanager
    def bind(self):
        with ExitStack() as stack:
            for name,value in (("prepare_candidates",self.collect_prepared),("leaf",self.run_leaf),("tx_rows",self.consume_rows)):
                old=self.ap[name];self.ap[name]=value;stack.callback(self.ap.__setitem__,name,old)
            stack.enter_context(patch.object(self.d,"event_sync",self.before_wait))
            if self.correlation:stack.enter_context(patch.object(self.d,"invoke",self.invoke_sample))
            yield self
    def report(self):
        need(not self.active and not self.cache and self.stats["prepared"]==self.stats["reused"]>0,"anchor overlap accounting")
        need(self.sample is None,"marker not retired")
        return dict(self.stats,scope="actual CPU cost work before existing done; sampled marker/done bracket includes launch gaps, not SM occupancy")

@contextmanager
def candidate_scope(*,correlation=False):
    import wide_persistent as wp
    old=wp.encode_stream
    def run(*args,**kw):
        need(kw["native"] is kw["device"] and kw["device"] is not None,"anchor overlap GPU owner")
        provider=AnchorCostOverlap(kw["encode_frame"],kw["device"],correlation=correlation)
        with provider.bind():
            receipt=old(*args,**kw)
        receipt["r7_anchor_cost_overlap"]=provider.report()
        return receipt
    with patch.object(wp,"encode_stream",run):yield
