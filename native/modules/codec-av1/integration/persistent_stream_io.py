"""Same-stream H2D/sentinel ordering, with one bounded pinned staging owner."""
import ctypes as C
from schedule_portfolio import need

class OrderedIO:
    def __init__(self,gpu,io_factory=None,sync_stream=None):
        if io_factory is None:
            from async_frontier import PinnedDriver
            io_factory=PinnedDriver
        self.gpu=gpu;self.d=gpu.d;self.stream=gpu.stream;self.done=gpu.done
        d=self.d
        need(self.stream is not None and self.done is not None and not hasattr(d,'pinned_buffers'),'ordered IO ownership')
        self.capacity=1920*1088*3//2
        self.io=io_factory(d);self.host=self.io.pin(self.capacity)
        if sync_stream is None:
            from driver import bind,V
            sync_stream=bind(C.CDLL('libcuda.so.1'),'cuStreamSynchronize',[V])
        self.sync_stream=sync_stream
        self.original_wait=d.event_sync;self.pending=False;self.failed=False
        self.stats=dict(pinned_host_bytes=self.capacity,uploads=0,upload_bytes=0,memsets=0,memset_bytes=0,staging_waits=0,done_waits=0)
        d.upload=self.upload;d.memset=self.memset;d.event_sync=self.wait
    def upload(self,p,data):
        try:
            need(not self.failed and type(data) is bytes and 0<len(data)<=self.capacity,'ordered H2D bound')
            self.d.transfer_bound(p,len(data))
            if self.pending:
                self.sync_stream(self.stream);self.pending=False;self.stats['staging_waits']+=1
            C.memmove(self.host,data,len(data))
            self.io.h2d(p,self.host,len(data),self.stream);self.pending=True
            self.stats['uploads']+=1;self.stats['upload_bytes']+=len(data)
        except BaseException:self.failed=True;raise
    def memset(self,p,value,n):
        try:
            need(not self.failed and type(value) is int and 0<=value<=255,'ordered memset value')
            self.d.transfer_bound(p,n);self.io.memset(p,value,n,self.stream)
            self.stats['memsets']+=1;self.stats['memset_bytes']+=n
        except BaseException:self.failed=True;raise
    def wait(self,event):
        try:
            need(not self.failed,'ordered IO failed')
            self.original_wait(event)
            if event is self.done:
                self.pending=False;self.stats['done_waits']+=1
        except BaseException:self.failed=True;raise
    def finish(self):
        need(not self.failed and not self.pending and self.d.context_destroyed and not self.d.cleanup_errors and self.stats['uploads']>0 and self.stats['memsets']>0 and self.stats['done_waits']>0,'ordered IO completion')
        return dict(self.stats,context_destroyed=True)
