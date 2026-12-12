"""Compose B03's eager anchor cache with C01's deferred first consume."""
from contextlib import contextmanager
from unittest.mock import patch
from anchor_cost_overlap import AnchorCostOverlap
from schedule_portfolio import need

class DeferredAnchorCost(AnchorCostOverlap):
    def __init__(self,*args,**kwargs):
        super().__init__(*args,**kwargs)
        self.finished_anchors=set()
        self.stats["prior_consumed_skipped"]=0
    def sample_prepared_launch(self,prepared):
        """Use the existing B03 first-cost bracket on prepared launches.
        No extra synchronization; done remains the actual ordered IO fence.
        """
        from motion_frontier import MOTION
        need(prepared.gpu is self.g and prepared.d is self.d and prepared.stream is self.g.stream,"prepared marker owner")
        if self.correlation and self.active and self.pending and self.g.transaction.state=="in_flight" and self.g.transaction.active[1]==MOTION.id and self.stats["waves"]%64==0:
            need(self.sample is None,"prepared marker credit")
            self.sample=self.g.transaction.active
            self.d.record(self.marker,prepared.stream)
    @contextmanager
    def bind(self):
        from prepared_resident import PreparedResident
        original=PreparedResident.invoke
        def invoke(prepared,*args,**kwargs):
            self.sample_prepared_launch(prepared)
            return original(prepared,*args,**kwargs)
        with super().bind():
            if self.correlation:
                with patch.object(PreparedResident,"invoke",invoke):yield self
            else:yield self
    def run_leaf(self,*args,**kwargs):
        need(not self.finished_anchors,"prior leaf anchors")
        try:return super().run_leaf(*args,**kwargs)
        finally:self.finished_anchors.clear()
    def consume_rows(self,v,p,x,y,index,prof):
        # A trial with no AC vectors may finish before the first deferred
        # GPU collection. Never prepare an anchor already consumed there.
        if self.active and self.pending is not None:
            for a in self.pending:
                if v is a["anchor"]:
                    expected=self.arguments(a)
                    need((p,x,y,index)==expected[1:5] and prof is expected[5],"deferred anchor identity")
                    need(id(v) not in self.finished_anchors,"duplicate anchor consume")
                    self.finished_anchors.add(id(v))
                    break
        return super().consume_rows(v,p,x,y,index,prof)
    def before_wait(self,event):
        old=self.pending
        if old is not None and self.active and event is self.g.done and self.g.transaction.state=="in_flight" and not self.cache:
            from motion_frontier import MOTION
            if self.g.transaction.active[1]==MOTION.id:
                self.pending=[a for a in old if id(a["anchor"]) not in self.finished_anchors]
                self.stats["prior_consumed_skipped"]+=len(old)-len(self.pending)
        try:return super().before_wait(event)
        finally:self.pending=old

@contextmanager
def deferred_cost_scope(*,correlation=False):
    import wide_persistent as wp
    old=wp.encode_stream
    def run(*args,**kwargs):
        need(kwargs["native"] is kwargs["device"] and kwargs["device"] is not None,"deferred anchor GPU owner")
        provider=DeferredAnchorCost(kwargs["encode_frame"],kwargs["device"],correlation=correlation)
        with provider.bind():receipt=old(*args,**kwargs)
        receipt["r7_anchor_cost_overlap"]=provider.report()
        return receipt
    with patch.object(wp,"encode_stream",run):yield
