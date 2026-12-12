"""Two pinned staging buffers for the existing ordered-stream H2D path.
Uses the existing provider's stream, event ownership and pinned allocator.
No new CUDA context or scheduler; candidate must be explicitly selected.
"""
import ctypes as C
from schedule_portfolio import need

class StagingPair:
    def __init__(self,gpu,io_factory=None):
        if io_factory is None:
            from async_frontier import PinnedDriver
            io_factory=PinnedDriver
        self.d=gpu.d;self.stream=gpu.stream
        need(self.stream is not None and not hasattr(self.d,"pinned_buffers"),"staging ownership")
        self.capacity=1920*1088*3//2
        self.io=io_factory(self.d)
        self.slots=[dict(host=self.io.pin(self.capacity),event=self.d.event(),pending=False,generation=0) for _ in range(2)]
        self.cursor=0;self.failed=False
        self.stats=dict(uploads=0,bytes=0,reuse_waits=0,peak_pending=0,pinned_bytes=2*self.capacity)
    def upload(self,p,data):
        need(not self.failed and type(data) is bytes and 0<len(data)<=self.capacity,"staging scope")
        try:
            self.d.transfer_bound(p,len(data))
            slot=self.slots[self.cursor]
            if slot["pending"]:
                self.d.event_sync(slot["event"])
                slot["pending"]=False
                self.stats["reuse_waits"]+=1
            C.memmove(slot["host"],data,len(data))
            # Mark pending before enqueue: ambiguous completion is never free.
            slot["generation"]+=1;slot["pending"]=True
            self.io.h2d(p,slot["host"],len(data),self.stream)
            self.d.record(slot["event"],self.stream)
            self.cursor^=1
            self.stats["uploads"]+=1;self.stats["bytes"]+=len(data)
            self.stats["peak_pending"]=max(self.stats["peak_pending"],sum(s["pending"] for s in self.slots))
        except BaseException:self.failed=True;raise
    def snapshot(self):
        return tuple(slot["generation"] if slot["pending"] else None for slot in self.slots)
    def completed_prefix(self,snapshot):
        need(not self.failed and len(snapshot)==2,"staging completion scope")
        for slot,generation in zip(self.slots,snapshot):
            if generation is not None and slot["pending"] and slot["generation"]==generation:
                slot["pending"]=False
    def drain(self):
        need(not self.failed,"staging poisoned; provider must destroy context")
        try:
            for slot in self.slots:
                if slot["pending"]:
                    self.d.event_sync(slot["event"]);slot["pending"]=False
        except BaseException:self.failed=True;raise
    def finish(self):
        need(not self.failed and not any(s["pending"] for s in self.slots) and self.d.context_destroyed and not self.d.cleanup_errors,"staging teardown")
        return dict(self.stats,context_destroyed=True)
