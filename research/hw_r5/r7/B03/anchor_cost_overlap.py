"""Move independent DC cost evaluation into existing resident GPU wait.

Only selected private encoder globals are patched inside encode_stream,
after native cost binding. No new context/stream/worker/algorithm.
"""
from contextlib import contextmanager,ExitStack
from unittest.mock import patch
from time import perf_counter_ns
from schedule_portfolio import need

class AnchorCostOverlap:
    def __init__(self,encoder,device):
        self.ap=encoder.__globals__;self.g=device;self.d=device.d
        self.prepare=self.ap["prepare_candidates"];self.rows=self.ap["tx_rows"];self.leaf=self.ap["leaf"]
        self.wait=self.d.event_sync;self.pending=None;self.cache={};self.active=False
        self.stats=dict(waves=0,prepared=0,reused=0,cpu_ns=0,peak_cache=0)
        need(device.motion_trials and device.stage_ns is None and device.source_frame is not None,"overlap route")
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
                for a in self.pending:
                    args=self.arguments(a);v=args[0]
                    need(id(v) not in self.cache and a["base"]["status"]=="OK" and a["base"]["sse"]==a["err"],"anchor immutable identity")
                    self.cache[id(v)]=(args,self.rows(*args))
                self.stats["cpu_ns"]+=perf_counter_ns()-start
                self.stats["waves"]+=1;self.stats["prepared"]+=len(self.cache)
                self.stats["peak_cache"]=max(self.stats["peak_cache"],len(self.cache))
        return self.wait(event)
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
            yield self
    def report(self):
        need(not self.active and not self.cache and self.stats["prepared"]==self.stats["reused"]>0,"anchor overlap accounting")
        return dict(self.stats,scope="independent actual CPU cost work before existing GPU done fence; not physical overlap")

@contextmanager
def candidate_scope():
    import wide_persistent as wp
    old=wp.encode_stream
    def run(*args,**kw):
        need(kw["native"] is kw["device"] and kw["device"] is not None,"anchor overlap GPU owner")
        provider=AnchorCostOverlap(kw["encode_frame"],kw["device"])
        with provider.bind():
            receipt=old(*args,**kw)
        receipt["r7_anchor_cost_overlap"]=provider.report()
        return receipt
    with patch.object(wp,"encode_stream",run):yield
