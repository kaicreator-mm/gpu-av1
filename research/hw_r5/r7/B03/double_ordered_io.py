"""Opt-in replacement for OrderedIO, preserving provider-owned stream/done.
The producer must record done on this same stream after its submitted work.
No additional stream, context, or independent device allocation.
"""
from staging_pair import StagingPair
from schedule_portfolio import need

class DoubleOrderedIO:
    def __init__(self,gpu,io_factory=None):
        self.d=gpu.d;self.stream=gpu.stream;self.done=gpu.done
        need(self.done is not None,"ordered completion event")
        self.original_wait=self.d.event_sync
        self.pair=StagingPair(gpu,io_factory)
        self.failed=False
        self.memsets=0;self.memset_bytes=0;self.done_waits=0
        self.d.upload=self.upload;self.d.memset=self.memset;self.d.event_sync=self.wait
    def upload(self,p,data):
        try:
            need(not self.failed,"ordered session failed")
            self.pair.upload(p,data)
        except BaseException:
            self.failed=True;raise
    def memset(self,p,value,n):
        try:
            need(not self.failed and type(value) is int and 0<=value<=255,"ordered memset value")
            self.d.transfer_bound(p,n)
            self.pair.io.memset(p,value,n,self.stream)
            self.memsets+=1;self.memset_bytes+=n
        except BaseException:
            self.failed=True;raise
    def wait(self,event):
        try:
            need(not self.failed,"ordered session failed")
            self.original_wait(event)
            if event is self.done:
                # Unlike assuming all recorded work preceded done, explicitly
                # drain any outstanding upload events. Safe even if producer
                # has already queued later work; no whole-stream sync.
                self.pair.drain()
                self.done_waits+=1
        except BaseException:
            self.failed=True;raise
    def finish(self):
        need(not self.failed and self.memsets>0 and self.done_waits>0 and self.pair.stats["uploads"]>0,"ordered IO completion")
        s=self.pair.finish()
        return dict(pinned_host_bytes=s["pinned_bytes"],uploads=s["uploads"],upload_bytes=s["bytes"],memsets=self.memsets,memset_bytes=self.memset_bytes,staging_waits=s["reuse_waits"],done_waits=self.done_waits,peak_pending=s["peak_pending"],context_destroyed=True)
