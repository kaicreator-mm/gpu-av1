"""Two bounded CUDA slots, single context-owning host thread.

Pinned input/output and device allocations are private per slot.
Each stream queues H2D, sentinel, kernel, D2H and a final event.
Completion/identity validation precedes slot reuse. No default promotion.
"""
from collections import deque
import ctypes as C
import time
from driver import bind,V,D,Z,U,CAP
from resource_contract import BufferTransaction,need
from wide_frontier import WIDE,pack_wide

class PinnedDriver:
    def __init__(self,d):
        self.d=d;lib=C.CDLL("libcuda.so.1")
        need(not hasattr(d,"pinned_buffers"),"pinned owner already exists")
        d.pinned_buffers=[]
        self.alloc=bind(lib,"cuMemHostAlloc",[C.POINTER(V),Z,U])
        d.pinned_free=bind(lib,"cuMemFreeHost",[V])
        self.h2d=bind(lib,"cuMemcpyHtoDAsync_v2",[D,V,Z,V])
        self.d2h=bind(lib,"cuMemcpyDtoHAsync_v2",[V,D,Z,V])
        self.memset=bind(lib,"cuMemsetD8Async",[D,C.c_ubyte,Z,V])
    def pin(self,n):
        p=V();self.alloc(C.byref(p),n,0);self.d.pinned_buffers.append((p,n));return p
    def enqueue(self,s,raw,length,kernel,count):
        d=self.d;d.transfer_bound(s.ps[0],len(raw));d.transfer_bound(s.ps[1],length)
        C.memmove(s.host_in,raw,len(raw))
        self.h2d(s.ps[0],s.host_in,len(raw),s.stream)
        self.memset(s.ps[1],255,length,s.stream)
        d.invoke(kernel,count,WIDE.block,[*s.ps,U(count)],s.stream)
        self.d2h(s.host_out,s.ps[1],length,s.stream)
        d.record(s.event,s.stream)
    def finish(self,s,length):
        self.d.event_sync(s.event)
        return C.string_at(s.host_out,length)

class Slot:
    def __init__(self,d,io,cap,scratch):
        self.ps=d.reserve(list(cap));self.host_in=io.pin(cap[0]);self.host_out=io.pin(cap[1])
        self.stream=d.stream();self.event=d.event()
        self.tx=BufferTransaction(cap,scratch,CAP);self.work=None

class AsyncFrontier:
    def __init__(self,n,io_factory=PinnedDriver):
        self.n=n;self.d=n.d;self.slots=[];self.pending=deque();self.failed=False
        self.stats=dict(submitted=0,completed=0,peak_in_flight=0,slot_reuses=0,preparations_with_outstanding=0,submit_ns=0,wait_and_decode_ns=0)
        cap=(WIDE.layout.max_input,WIDE.layout.max_output);self.extra_bytes=2*sum(cap)
        # Motion and narrow AC are never launched while these slots are
        # pending. Within async mode conservatively reserve BOTH scratch
        # bounds, not only the largest individual launch.
        self.slot_scratch=self.d.scratch_bound(n.frontier_kernel,WIDE.layout.candidates,WIDE.block)
        self.scratch=max(n.scratch,2*self.slot_scratch)
        self.d.guard_scratch(self.scratch,self.extra_bytes)
        need(n.transaction.cap>=self.extra_bytes+sum(n.alloc_sizes)+self.scratch,"async aggregate cap")
        self.io=io_factory(self.d)
        for _ in range(2):self.slots.append(Slot(self.d,self.io,cap,self.slot_scratch))
        self.d.guard_scratch(self.scratch)
        self.stats["pinned_host_bytes"]=self.extra_bytes
    def poison(self):
        self.failed=True;self.n.failed=True;self.n.transaction.poison()
        for s in self.slots:s.tx.poison()
    def submit(self,waves):
        n=self.n
        try:
            need(not self.failed and not n.failed and not n.closed and n.wave.state=="ready" and n.transaction.state=="ready","async frontier state")
            # Validate new work before retiring anything; failure poisons
            # the session and no subsequent result may publish.
            req,packed=pack_wide(waves,n.geometry)
            need(all(r.qindex==n.qindex and r.ordinal<n.native.max_frames*n.native.blocks_per_frame for r in req),"async quantizer/ordinal")
            completed=[]
            if len(self.pending)==2:completed.append(self.take())
            s=next(s for s in self.slots if s.work is None)
            raw,length,tickets=packed;count=len(tickets)
            n.epoch.admit(req)
            if s.tx.generation:self.stats["slot_reuses"]+=1
            token=s.tx.begin(WIDE,raw,length,len(req),count)
            s.work=(req,packed,token);self.pending.append(s)
            start=time.perf_counter_ns()
            self.io.enqueue(s,raw,length,n.frontier_kernel,count)
            self.stats["submit_ns"]+=time.perf_counter_ns()-start
            self.stats["submitted"]+=1;self.stats["peak_in_flight"]=max(self.stats["peak_in_flight"],len(self.pending))
            return completed
        except BaseException:self.poison();raise
    def take(self):
        try:
            need(not self.failed and self.pending,"async consume state")
            s=self.pending[0];req,packed,token=s.work
            raw,length,tickets=packed;start=time.perf_counter_ns()
            data=self.io.finish(s,length)
            out=self.n.decode_frontier(req,packed,data)
            s.tx.complete(token,data)
            self.pending.popleft();s.work=None
            count=len(tickets);m=self.n.metrics
            for key,v in (("batches",1),("ac",count),("compact_batches",1),("compact_ac",count),("wide_batches",1),("wide_groups",len(req)),("wide_ac",count),("frontier_batches",1),("frontier_groups",len(req)),("frontier_ac",count),("frontier_saved_launches",len(req)-1),("upload_bytes",len(raw)),("download_bytes",length)):m[key]+=v
            m["wide_max_grid"]=max(m["wide_max_grid"],count)
            self.stats["wait_and_decode_ns"]+=time.perf_counter_ns()-start
            self.stats["completed"]+=1
            return req,out
        except BaseException:self.poison();raise
    def drain(self):
        while self.pending:yield self.take()
    def prep_started(self):
        if self.pending:self.stats["preparations_with_outstanding"]+=1
    def require_drained(self):
        need(not self.failed and not self.pending and all(s.work is None and s.tx.state=="ready" for s in self.slots),"async incomplete retirement")
    def report(self,confirmed):
        for s in self.slots:s.tx.retire(confirmed)
        return dict(self.stats,device_bytes=self.extra_bytes,aggregate_scratch_bound=self.scratch,slot_transactions=[s.tx.report() for s in self.slots],scope="host outstanding counts, not physical simultaneous activity; timings may overlap")
