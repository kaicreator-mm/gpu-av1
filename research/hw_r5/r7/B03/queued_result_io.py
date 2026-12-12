"""Pinned result transfer on the existing single ordered stream.
Only the active BufferTransaction's exact output range is staged.
No new context/stream or speculative work. Completion includes D2H.
"""
import ctypes as C
from persistent_stream_io import OrderedIO
from schedule_portfolio import need

class QueuedResultIO(OrderedIO):
    def __init__(self,gpu,io_factory=None,sync_stream=None):
        need(gpu.transaction.state=="ready" and gpu.motion_trials and gpu.stage_ns is None,"queued result scope")
        super().__init__(gpu,io_factory,sync_stream)
        self.output_cap=gpu.transaction.capacities[1]
        need(0<self.output_cap<=4*1024*1024,"result pinned cap")
        self.host_out=self.io.pin(self.output_cap)
        self.stats["pinned_host_bytes"]+=self.output_cap
        self.stats.update(queued_downloads=0,queued_download_bytes=0,other_downloads=0)
        self.original_record=self.d.record;self.original_download=self.d.download
        self.result=None
        self.d.record=self.record;self.d.download=self.download;self.d.event_sync=self.wait
    def record(self,event,stream):
        try:
            need(not self.failed,"queued result failed")
            if event is self.done:
                need(stream is self.stream and self.result is None,"result completion ownership")
                tx=self.gpu.transaction
                if tx.state=="in_flight":
                    token=tx.active;length=token[2];ptr=self.gpu.ps[1]
                    need(0<length<=self.output_cap,"result range")
                    self.d.transfer_bound(ptr,length)
                    self.result=(token,ptr,length,False)
                    self.io.d2h(self.host_out,ptr,length,stream)
            self.original_record(event,stream)
        except BaseException:self.failed=True;raise
    def wait(self,event):
        try:
            super().wait(event)
            if event is self.done and self.result is not None:
                token,ptr,length,complete=self.result
                need(not complete and self.gpu.transaction.active==token,"result fence identity")
                self.result=(token,ptr,length,True)
        except BaseException:self.failed=True;raise
    def download(self,p,n):
        try:
            need(not self.failed,"queued result failed")
            if self.result is None:
                need(self.gpu.transaction.state!="in_flight","missing queued transaction")
                self.stats["other_downloads"]+=1
                return self.original_download(p,n)
            token,ptr,length,complete=self.result
            need(complete and p is ptr and n==length and self.gpu.transaction.active==token,"result consume identity")
            raw=C.string_at(self.host_out,n)
            self.stats["queued_downloads"]+=1;self.stats["queued_download_bytes"]+=n
            self.result=None
            return raw
        except BaseException:self.failed=True;raise
    def finish(self):
        need(self.result is None and self.stats["queued_downloads"]>0,"queued result retirement")
        return super().finish()
