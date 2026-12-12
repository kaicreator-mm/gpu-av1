"""Bounded prepared launches for the existing resident-motion score kernel.
Cache immutable parameters and exact scratch attributes within one context.
Keep the inherited driver cap check and launch accounting on every dispatch.
"""
import ctypes as C
from driver import V,U
from motion_frontier import MOTION
from schedule_portfolio import need

class PreparedResident:
    def __init__(self,gpu):
        d=gpu.d
        need(not d.closed and not gpu.closed and not gpu.failed and gpu.motion_trials
             and gpu.transaction.state=="ready" and not gpu.small_kernels
             and gpu.stream is not None and gpu.resident_kernel is not None,"prepared resident scope")
        self.gpu=gpu;self.d=d;self.stream=gpu.stream;self.kernel=gpu.resident_kernel
        self.ptrs=(*gpu.ps,gpu.source_ptr)
        need(len(self.ptrs)==3 and len({id(x) for x in self.ptrs})==3,"resident pointer ownership")
        self.values=tuple(x.value for x in self.ptrs)
        self.kernel_value=self.kernel.value;self.stream_value=self.stream.value
        self.context=d.ctx;self.context_value=d.ctx.value
        need(self.context_value and self.kernel_value and self.stream_value and all(self.values),"resident handles")
        self.capacities=tuple(next((n for q,n in d.buffers if q is x),0) for x in self.ptrs)
        need(all(self.capacities),"resident allocations")
        self.entries={}
        self.scratch_one=d.scratch_bound(self.kernel,1,MOTION.block)
        need(type(self.scratch_one) is int and self.scratch_one>=0,"resident scratch")
        d.guard_scratch(self.scratch_one*MOTION.layout.candidates)
        self.stats=dict(launches=0,parameter_builds=0,scratch_queries=1,cache_hits=0)
    def invoke(self,kernel,count,block):
        g=self.gpu;d=self.d
        need(not g.closed and not g.failed and not d.closed and g.d is d
             and d.ctx is self.context and d.ctx.value==self.context_value
             and g.stream is self.stream and self.stream.value==self.stream_value
             and g.resident_kernel is self.kernel and kernel is self.kernel
             and kernel.value==self.kernel_value and block==MOTION.block
             and type(count) is int and 1<=count<=MOTION.layout.candidates
             and g.transaction.state=="in_flight" and g.transaction.active[1]==MOTION.id,"prepared launch scope")
        live=(*g.ps,g.source_ptr)
        need(len(live)==3 and all(a is b for a,b in zip(live,self.ptrs))
             and tuple(x.value for x in live)==self.values
             and tuple(next((n for q,n in d.buffers if q is x),0) for x in live)==self.capacities,"resident allocation drift")
        d.guard_scratch(self.scratch_one*count)
        if count not in self.entries:
            args=[self.ptrs[0],self.ptrs[1],U(count),self.ptrs[2]]
            params=(V*len(args))(*(C.cast(C.byref(x),V) for x in args))
            self.entries[count]=(args,params)
            self.stats["parameter_builds"]+=1
        else:self.stats["cache_hits"]+=1
        args,params=self.entries[count]
        need(args[2].value==count,"resident grid identity")
        d.launch(kernel,count,1,1,block,1,1,0,self.stream,params,None)
        d.launches+=1;d.node_executions+=1;self.stats["launches"]+=1
    def report(self):
        return dict(self.stats,entries=len(self.entries),scope="prepared resident launch API, not fewer kernels")
