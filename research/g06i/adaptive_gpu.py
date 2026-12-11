"""Resident mixed-size AC inverse for the existing adaptive CPU scheduler.

Only AC inverse/reconstruction is offloaded. DC anchors, coefficient
projection, motion, RD, entropy and filters remain on the CPU.
No speculative prediction, fallback, or per-candidate device allocation.
"""
import time,struct,os,ctypes as C
import ac_wire as acwire
from driver import Device,U,failure_receipt,CAP
from resource_contract import COMPACT,FRONTIER,FULL,RESIDENT,SMALL_COMPACT,SMALL_FRONTIER,SMALL_RESIDENT,BufferTransaction,FrameEpoch,eligible
from score_scheduler import ScoreWave,GPU_COMPACT,GPU_FRONTIER,GPU_RESIDENT
from scheduling_policy import sm70_limits,fingerprint
from hashlib import sha256
import inverse_cli as abi

CAPACITY=2
SIZES=(CAPACITY*abi.IN*4,CAPACITY*abi.OUT*4)

def need(ok,msg):
    if not ok:raise RuntimeError(msg)

def native_adaptive_policy(geometry,env):
    # Explicit native root/child experiment; default compact/event unchanged.
    # Small-score may be compared only on explicit root/child waves.
    # Other combinations remain excluded.
    if geometry==(1920,1088):
        flags=("GPU_AV1_EXPERIMENTAL_FRONTIER","GPU_AV1_EXPERIMENTAL_COMPACT_WAVES",
               "GPU_AV1_EXPERIMENTAL_CHILD_WAVES","GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE",
               "GPU_AV1_EXPERIMENTAL_SMALL_SCORE","GPU_AV1_EXPERIMENTAL_LOOP_FILTERS",
               "GPU_AV1_EXPERIMENTAL_FILTER_CHAIN","GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY",
               "GPU_AV1_EXPERIMENTAL_SERIAL","GPU_AV1_EXPERIMENTAL_CODEC_OPERATIONS")
        allowed=tuple(env.get(f,"0") for f in flags)
        need(allowed in (("0",)*len(flags), ("1","0","0")+("0",)*(len(flags)-3), ("1","0","1")+("0",)*(len(flags)-3), ("1","0","1","0","1")+("0",)*(len(flags)-5)),"native adaptive requires baseline CUDA compact/event or explicit root/child waves")

class AdaptiveGPU:
    def __init__(self,cubin,native,wide_fixed=False,*,wide_motion=False,wide_motion_batch=False,wide_motion_resident=False,wide_motion_shared=False,wide_motion_compact=False,wide_motion_trials=False):
        native_adaptive_policy(native.geometry,os.environ)
        need(type(wide_motion) is bool and type(wide_motion_batch) is bool and type(wide_motion_resident) is bool and type(wide_motion_shared) is bool and type(wide_motion_compact) is bool and type(wide_motion_trials) is bool,"explicit wide motion scope")
        need(not wide_motion_trials or wide_motion_resident,"motion trials require resident score")
        self.motion_trials=wide_motion_trials
        need(not wide_motion_compact or wide_motion_shared,"compact prediction requires shared motion")
        need(not wide_motion_shared or wide_motion_resident,"shared motion requires resident scope")
        need(not wide_motion_resident or wide_motion_batch,"resident motion requires batch scope")
        need(not wide_motion_batch or (wide_motion and not wide_fixed and native.geometry==(1920,1088) and not any(v!="0" for k,v in os.environ.items() if k.startswith("GPU_AV1_EXPERIMENTAL_"))),"explicit motion batch scope")
        self.wide_fixed=wide_fixed;self.native=native;self.d=None;self.failed=False;self.closed=False;self.transaction=None;self.wave=None;self.source_frame=None;self.filters=None;self.partition_motion_gpu=None;self.epoch=FrameEpoch(native.geometry[0]*native.geometry[1]*3//2,native.max_frames)
        self.metrics=dict(batches=0,ac=0,dc=0,upload_bytes=0,download_bytes=0,
                          wall_ms=0.0,compact_batches=0,compact_ac=0,serial_batches=0,by_size={16:0,32:0,64:0})
        try:
            self.d=Device(cubin);d=self.d
            self.kernel=d.function("inverse_blocks")
            self.score_kernel=d.function("adaptive_score")
            self.stream=d.stream();self.done=d.event()
            self.scratch=max(d.scratch_bound(self.kernel,CAPACITY,64),d.scratch_bound(self.score_kernel,CAPACITY,64))
            d.guard_scratch(self.scratch,sum(SIZES))
            flag_frontier=os.environ.get("GPU_AV1_EXPERIMENTAL_FRONTIER","0")
            need(flag_frontier in ("0","1"),"frontier flag")
            self.mixed_enabled=flag_frontier=="1" or wide_motion_batch
            flag_compact=os.environ.get("GPU_AV1_EXPERIMENTAL_COMPACT_WAVES","0")
            need(flag_compact in ("0","1") and not (flag_compact=="1" and self.mixed_enabled),"exclusive compact/frontier wave policy")
            self.frontier_enabled=self.mixed_enabled or flag_compact=="1"
            flag_child=os.environ.get("GPU_AV1_EXPERIMENTAL_CHILD_WAVES","0")
            need(flag_child in ("0","1") and (flag_child=="0" or self.frontier_enabled),"child wave flag requires frontier")
            self.child_waves_enabled=flag_child=="1"
            self.alloc_sizes=SIZES
            if self.mixed_enabled:
                from candidate_frontier import MAX_INPUT,MAX_OUTPUT,MAX_CANDIDATES
                self.frontier_kernel=d.function("adaptive_frontier")
                self.scratch=max(self.scratch,d.scratch_bound(self.frontier_kernel,MAX_CANDIDATES,64))
                self.alloc_sizes=tuple(max(a,b) for a,b in zip(SIZES,(MAX_INPUT,MAX_OUTPUT)))
                d.guard_scratch(self.scratch,sum(self.alloc_sizes))
                self.metrics.update(frontier_batches=0,frontier_groups=0,frontier_ac=0,frontier_saved_launches=0)
            if wide_fixed:
                from wide_frontier import WIDE
                need(self.mixed_enabled and self.child_waves_enabled and native.geometry==(1920,1088),"wide fixed profile")
                self.scratch=max(self.scratch,d.scratch_bound(self.frontier_kernel,WIDE.layout.candidates,WIDE.block))
                self.alloc_sizes=tuple(max(a,b) for a,b in zip(self.alloc_sizes,(WIDE.layout.max_input,WIDE.layout.max_output)))
                d.guard_scratch(self.scratch,sum(self.alloc_sizes))
                self.metrics.update(wide_batches=0,wide_groups=0,wide_ac=0,wide_max_grid=0)
            # Fake drivers must explicitly provide an emulated profile;
            # missing physical attributes are not a hardware discovery.
            self.device_profile=getattr(d,"hardware_profile",None)
            need(self.device_profile is not None,"missing driver resource profile")
            for variant in (FULL,COMPACT):
                eligible(variant,self.device_profile)
            if self.mixed_enabled:eligible(FRONTIER,self.device_profile,explicit_candidate=True)
            resident=os.environ.get("GPU_AV1_EXPERIMENTAL_RESIDENT_SOURCE","0")
            need(resident in ("0","1") and (resident=="0" or self.mixed_enabled),"resident source requires frontier")
            resident_bytes=0
            if resident=="1" or wide_motion_resident:
                from resident_source import SourceFrame
                self.source_frame=SourceFrame(native.geometry)
                resident_bytes=self.source_frame.capacity
                self.resident_kernel=d.function("adaptive_resident")
                eligible(RESIDENT,self.device_profile,True)
                if wide_motion_trials:
                    from motion_frontier import MOTION
                    need(set(MOTION.requires)<=set(self.device_profile["capabilities"]) and self.device_profile["max_threads_per_block"]>=MOTION.block,"motion wave hardware")
                    self.alloc_sizes=tuple(max(a,b) for a,b in zip(self.alloc_sizes,(MOTION.layout.max_input,MOTION.layout.max_output)))
                self.scratch=max(self.scratch,d.scratch_bound(self.resident_kernel,18 if wide_motion_trials else 6,64))
                d.guard_scratch(self.scratch,sum(self.alloc_sizes)+resident_bytes)
            small=os.environ.get("GPU_AV1_EXPERIMENTAL_SMALL_SCORE","0")
            need(small in ("0","1"),"small score flag")
            self.small_kernels={}
            if small=="1":
                variants=[(COMPACT,SMALL_COMPACT,2)]
                if self.mixed_enabled:variants.append((FRONTIER,SMALL_FRONTIER,6))
                if self.source_frame is not None:variants.append((RESIDENT,SMALL_RESIDENT,6))
                for base,variant,count in variants:
                    eligible(variant,self.device_profile,True)
                    f=d.function(variant.symbol)
                    self.small_kernels[base.id]=(variant,f)
                    self.scratch=max(self.scratch,d.scratch_bound(f,count,variant.block))
                d.guard_scratch(self.scratch,sum(self.alloc_sizes)+resident_bytes)
            self.metrics.update(small_batches=0,small_ac=0,small_by_size={16:0,32:0},small_generic_ac=0)
            filter_flag=os.environ.get("GPU_AV1_EXPERIMENTAL_LOOP_FILTERS","0")
            need(filter_flag in ("0","1"),"loop filter flag")
            filter_bytes=0
            if filter_flag=="1":
                from filter_gpu import FilterGPU
                self.filters=FilterGPU(self)
                filter_bytes=sum(self.filters.sizes)
                self.scratch=max(self.scratch,self.filters.scratch)
                d.guard_scratch(self.scratch,sum(self.alloc_sizes)+resident_bytes+filter_bytes)
            motion_flag=os.environ.get("GPU_AV1_EXPERIMENTAL_PARTITION_MOTION","0")
            need(motion_flag in ("0","1"),"partition motion flag")
            motion_bytes=0
            if motion_flag=="1" or wide_motion:
                need(native.geometry==(1920,1088) and filter_bytes==0 and (resident_bytes==0 or wide_motion_resident) and not self.small_kernels and os.environ.get("GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY","0")=="0","native GPU partition motion scope")
                if wide_motion:
                    need(motion_flag=="0" and self.frontier_enabled==wide_motion_batch and not wide_fixed and os.environ.get("GPU_AV1_EXPERIMENTAL_PARTITION_FRACTIONAL","0")=="0","explicit wide compact motion scope")
                else:need(self.mixed_enabled and self.child_waves_enabled,"native GPU partition motion requires root/child")
                from partition_motion_gpu import PartitionMotionGPU
                self.partition_motion_gpu=PartitionMotionGPU(self,**({"fractional":True,"shared_source":wide_motion_shared,"compact_prediction":wide_motion_compact} if wide_motion else {}))
                motion_bytes=sum(self.partition_motion_gpu.sizes)
                self.scratch=max(self.scratch,self.partition_motion_gpu.scratch)
                d.guard_scratch(self.scratch,sum(self.alloc_sizes)+resident_bytes+motion_bytes)
            self.transaction=BufferTransaction(self.alloc_sizes,self.scratch,CAP-resident_bytes-filter_bytes-motion_bytes)
            resource=os.environ.get("GPU_AV1_EXPERIMENTAL_RESOURCE_POLICY","0")
            need(resource in ("0","1") and (resource=="0" or self.mixed_enabled),"resource policy requires frontier")
            limits=sm70_limits(self.device_profile,max([d.scratch_bound(self.resident_kernel if self.source_frame is not None else self.frontier_kernel,1,64)]+[d.scratch_bound(f,1,v.block) for v,f in self.small_kernels.values()]),sum(self.alloc_sizes)+resident_bytes+filter_bytes,CAP) if resource=="1" else None
            identity=fingerprint(self.device_profile,sha256(cubin).hexdigest(),"physical_cuda_host" if self.device_profile["physical"] else "emulated_cuda_host") if resource=="1" else None
            self.wave=ScoreWave("cuda_resource" if resource=="1" else "cuda_frontier" if self.mixed_enabled else "cuda_compact",
                                acwire.scan_for,acwire.validate_coeff,self.device_profile,limits,identity,resident=self.source_frame)
            if wide_motion_trials:
                from motion_frontier import scheduler_type,prepare
                self.wave=scheduler_type()("cuda_frontier",acwire.scan_for,acwire.validate_coeff,self.device_profile,resident=self.source_frame,motion_prepare=prepare)
            self.ps=d.reserve(list(self.alloc_sizes))
            if self.source_frame is not None:self.source_ptr=d.reserve([resident_bytes])[0]
            if self.filters is not None:self.filters.allocate()
            if self.partition_motion_gpu is not None:self.partition_motion_gpu.allocate()
            # The prepared Driver transaction has host-emulated evidence.
            # Keep the physically qualified event path as default until
            # an actual V100 A/B succeeds.
            flag=os.environ.get("GPU_AV1_EXPERIMENTAL_SERIAL","0")
            need(flag in ("0","1"),"experimental serial flag")
            prepare=getattr(d,"prepare_serial_pair",None) if flag=="1" else None
            need(flag!="1" or prepare is not None,"prepared serial driver unavailable")
            self.serial={c:prepare(self.score_kernel,c,64,*self.ps) for c in (1,2)} if prepare else {}
            timing=os.environ.get("GPU_AV1_PROFILE_STAGES","0")
            need(timing in ("0","1"),"stage measurement flag")
            need(timing!="1" or not self.serial,"stage measurement requires event path")
            need(not self.mixed_enabled or flag=="0","frontier experimental path excludes prepared serial")
            need(not self.small_kernels or flag=="0","small score excludes prepared serial")
            self.stage_ns=None
            if timing=="1":
                self.start_event=d.event()
                self.stage_ns={k:0 for k in ("validate_pack","h2d_api","sentinel_api","start_event_api","submit_api","end_event_api","wait_api","d2h_api","unmarshal","device_interval")}
                self.stage_count=0
        except BaseException as exc:
            self.failed=True;self.close(exc)

    def __getattr__(self,name):
        return getattr(self.native,name)

    def begin_filter_chain(self,index,raw,geometry,stages):
        if self.filters is not None and self.filters.chain_enabled:
            self.filters.begin_chain(index,raw,geometry,stages);return True
        return False

    def finish_filter_chain(self,index,pixels):
        self.filters.finish_chain(index,pixels)

    def deblock(self,*args,**kwargs):
        return (self.filters or self.native).deblock(*args,**kwargs)
    def cdef(self,*args,**kwargs):
        return (self.filters or self.native).cdef(*args,**kwargs)
    def restoration(self,*args,**kwargs):
        return (self.filters or self.native).restoration(*args,**kwargs)

    def begin_frame(self,index,key,reference):
        need(not self.closed and not self.failed and self.transaction.state=="ready" and self.wave.state=="ready","frame begin unavailable")
        self.epoch.begin(index,key,reference)

    def stage_source(self,index,pixels):
        if self.source_frame is None:return
        try:
            need(not self.closed and not self.failed and self.epoch.active is not None and self.epoch.active[0]==index and self.transaction.state=="ready" and self.wave.state=="ready","resident source stage state")
            self.source_frame.begin(index,pixels,lambda raw:self.d.upload(self.source_ptr,raw))
        except BaseException:
            self.failed=True;self.transaction.poison();raise

    def partition_search(self,*args):
        if self.partition_motion_gpu is None:return self.native.partition_search(*args)
        try:
            need(not self.closed and not self.failed and self.transaction.state=="ready" and self.wave.state=="ready","partition motion state")
            return self.partition_motion_gpu.search(*args)
        except BaseException:
            self.failed=True;self.transaction.poison();raise

    def refine_partition_gpu(self,*args):
        need(self.partition_motion_gpu is not None and self.partition_motion_gpu.fractional,"fractional unavailable")
        try:
            need(not self.closed and not self.failed and self.transaction.state=="ready" and self.wave.state=="ready","fractional state")
            return self.partition_motion_gpu.refine(*args)
        except BaseException:
            self.failed=True;self.transaction.poison();raise

    def publish_frame(self,index,pixels):
        need(not self.closed and not self.failed and self.transaction.state=="ready" and self.wave.state=="ready","frame publish unavailable")
        if self.filters is not None:self.filters.admit_publication(index,pixels)
        if self.partition_motion_gpu is not None:self.partition_motion_gpu.publish(index)
        self.epoch.publish(index,pixels)
        if self.filters is not None:self.filters.retire_publication()
        if self.source_frame is not None:
            try:self.source_frame.finish(index)
            except BaseException:
                self.failed=True;self.transaction.poison();raise

    def candidates(self,descriptors):
        need(not self.closed and not self.failed,"adaptive GPU session unavailable")
        try:
            need(type(descriptors) is list and 1<=len(descriptors)<=CAPACITY,"candidate batch bound")
            for b in descriptors:self.native._descriptor(b)
            out=[None]*len(descriptors);ac=[];mapping=[]
            for i,b in enumerate(descriptors):
                if any(b["coeff"][1:]):
                    ac.append(dict(b,ordinal=i));mapping.append(i)
                else:
                    out[i]=self.native._dc(b);self.metrics["dc"]+=1
            if ac:
                d=self.d;t=time.perf_counter()
                raw=abi.packed(ac);count=len(ac);length=count*abi.OUT*4
                need(len(raw)==count*abi.IN*4,"GPU input ABI")
                token=self.transaction.begin(FULL,raw,length,count,count)
                d.upload(self.ps[0],raw)
                d.memset(self.ps[1],255,length)
                d.invoke(self.kernel,count,64,[*self.ps,U(count)],self.stream)
                d.record(self.done,self.stream);d.event_sync(self.done)
                data=d.download(self.ps[1],length)
                need(len(data)==length,"GPU output ABI")
                values=abi.project(ac,data)
                need(len(values)==count,"GPU candidate count")
                for i,v in zip(mapping,values):
                    need(v["ordinal"]==i and v["status"] in ("OK","NONCONFORMING_ARITHMETIC"),"GPU candidate identity/status")
                    out[i]=dict(v,ordinal=descriptors[i]["ordinal"])
                self.transaction.complete(token,data)
                m=self.metrics;m["batches"]+=1;m["ac"]+=count
                m["upload_bytes"]+=len(raw);m["download_bytes"]+=length
                m["wall_ms"]+=(time.perf_counter()-t)*1000
                for b in ac:m["by_size"][b["size"]]+=1
            need(all(v is not None for v in out),"missing GPU candidate")
            return out
        except BaseException:
            self.failed=True
            if self.transaction is not None:self.transaction.poison()
            raise

    def adaptive_anchor(self,n,src,pred,candidates,ordinal):
        need(not self.closed and not self.failed,"adaptive GPU session unavailable")
        try:
            result=self.native.adaptive_anchor(n,src,pred,candidates,ordinal)
            self.metrics["dc"]+=1
            return result
        except BaseException:
            self.failed=True
            if self.transaction is not None:self.transaction.poison()
            raise

    def _score_variant(self,base,kernel,sizes):
        if base.id in self.small_kernels and all(n in (16,32) for n in sizes):
            return self.small_kernels[base.id]
        return base,kernel

    def _count_small(self,variant,sizes):
        if not self.small_kernels:return
        m=self.metrics
        if variant.block==32:
            m["small_batches"]+=1;m["small_ac"]+=len(sizes)
            for n in sizes:m["small_by_size"][n]+=1
        else:m["small_generic_ac"]+=len(sizes)

    def score_candidates(self,n,src,pred,vectors,ordinal):
        """Sparse same-block group; return only actual recon and device SSE."""
        need(not self.closed and not self.failed,"adaptive GPU session unavailable")
        try:
            need(n in (16,32,64) and len(src)==len(pred)==n*n,"compact pixels")
            need(type(ordinal) is int and 0<=ordinal<self.native.max_frames*self.native.blocks_per_frame,"compact ordinal")
            need(type(vectors) is list and 1<=len(vectors)<=CAPACITY,"compact batch")
            measured=self.stage_ns is not None
            if measured:stamp=time.perf_counter_ns()
            scan=acwire.scan_for(n)
            for v in vectors:
                acwire.validate_coeff(v,n)
                need(any(v[p] for p in scan[1:]),"compact AC only")
            count=len(vectors);stride=12+n*n;length=count*stride
            raw=struct.pack("<"+"i"*(2+16*count),n,self.qindex,*(v[p] for v in vectors for p in scan))+bytes(src)+bytes(pred)
            d=self.d;t=time.perf_counter()
            if measured:self.stage_ns["validate_pack"]+=time.perf_counter_ns()-stamp
            need(len(raw)==8+64*count+2*n*n,"compact input ABI")
            variant,kernel=self._score_variant(COMPACT,self.score_kernel,[n]*count)
            token=self.transaction.begin(variant,raw,length,1,count)
            if count in self.serial:
                data=self.serial[count](raw,length)
                self.metrics["serial_batches"]+=1
            elif measured:
                data=self._timed_event(kernel,count,raw,length,block=variant.block)
                stamp=time.perf_counter_ns()
            else:
                # Diagnostic injected driver without prepared protocol.
                d.upload(self.ps[0],raw);d.memset(self.ps[1],255,length)
                d.invoke(kernel,count,variant.block,[*self.ps,U(count)],self.stream)
                d.record(self.done,self.stream);d.event_sync(self.done)
                data=d.download(self.ps[1],length)
            need(len(data)==length,"compact output ABI")
            out=[]
            for i in range(count):
                off=i*stride;ticket,e,sse=struct.unpack_from("<iii",data,off)
                need(ticket==i and e>=0,"compact ticket/status")
                if e:
                    axis,v=divmod(e-1,64*4096);vec,rem=divmod(v,4096)
                    stage,op=divmod(rem-1,128);op,comp=divmod(op,2)
                    need(axis in (0,1) and 0<=vec<n and 2<=stage<=31 and sse==-1,"compact failure")
                    out.append(dict(ordinal=ordinal,status="NONCONFORMING_ARITHMETIC",axis=("row","column")[axis],vector=vec,stage=stage,operation=op,component=comp))
                else:
                    need(0<=sse<=n*n*65025,"compact SSE")
                    out.append(dict(ordinal=ordinal,status="OK",recon=list(data[off+12:off+stride]),sse=sse))
            if measured:
                self.stage_ns["unmarshal"]+=time.perf_counter_ns()-stamp
                self.stage_count+=1
            self.transaction.complete(token,data)
            self._count_small(variant,[n]*count)
            m=self.metrics;m["batches"]+=1;m["ac"]+=count;m["compact_batches"]+=1;m["compact_ac"]+=count
            m["upload_bytes"]+=len(raw);m["download_bytes"]+=length
            m["wall_ms"]+=(time.perf_counter()-t)*1000;m["by_size"][n]+=count
            return out
        except BaseException:
            self.failed=True
            if self.transaction is not None:self.transaction.poison()
            raise

    def _timed_event(self,kernel,count,raw,length,extra=(),block=64):
        # Consecutive host intervals; device event time overlaps host
        # submit/wait and is not an additional wall-time component.
        d=self.d
        def timed(key,fn,*args):
            start=time.perf_counter_ns();value=fn(*args)
            self.stage_ns[key]+=time.perf_counter_ns()-start
            return value
        timed("h2d_api",d.upload,self.ps[0],raw)
        timed("sentinel_api",d.memset,self.ps[1],255,length)
        timed("start_event_api",d.record,self.start_event,self.stream)
        timed("submit_api",d.invoke,kernel,count,block,[*self.ps,U(count),*extra],self.stream)
        timed("end_event_api",d.record,self.done,self.stream)
        timed("wait_api",d.event_sync,self.done)
        elapsed=C.c_float();d.elapsed(C.byref(elapsed),self.start_event,self.done)
        need(0<=elapsed.value<float("inf"),"invalid device interval")
        self.stage_ns["device_interval"]+=round(elapsed.value*1e6)
        return timed("d2h_api",d.download,self.ps[1],length)

    def _dispatch_wave(self,batch):
        if self.motion_trials:
            need(batch.implementation.id==GPU_RESIDENT.id,"motion resident dispatch")
            return self._score_frontier(batch.requests,batch.packed,True)
        if batch.implementation==GPU_COMPACT:
            r=batch.requests[0]
            return (self.score_candidates(r.size,r.src,r.pred,list(r.vectors),r.ordinal),)
        need(batch.implementation in (GPU_FRONTIER,GPU_RESIDENT),"CUDA execution plan")
        return self._score_frontier(batch.requests,batch.packed,batch.implementation==GPU_RESIDENT)

    def submit_score_wave(self,requests):
        need(not self.closed and not self.failed,"score scheduler unavailable")
        try:
            need(all(r.qindex==self.qindex and 0<=r.ordinal<self.native.max_frames*self.native.blocks_per_frame for r in requests),"frontier quantizer/ordinal")
            self.epoch.admit(requests)
            return self.wave.execute(requests,self._dispatch_wave)
        except BaseException:
            self.failed=True;self.wave.poison();self.transaction.poison();raise

    def consume_score_wave(self,token,request):
        need(not self.closed and not self.failed,"score scheduler unavailable")
        try:return self.wave.consume(token,request)
        except BaseException:
            self.failed=True;self.transaction.poison();raise

    def score_frontier(self,requests):
        need(self.frontier_enabled,"frontier unavailable")
        token=self.submit_score_wave(requests)
        return tuple(self.consume_score_wave(token,r) for r in requests)

    def _score_frontier(self,requests,packed,resident=False,wide=False):
        need(self.mixed_enabled and not self.closed and not self.failed,"frontier unavailable")
        try:
            need(all(r.qindex==self.qindex and r.ordinal<self.native.max_frames*self.native.blocks_per_frame for r in requests),"frontier quantizer/ordinal")
            measured=self.stage_ns is not None
            if measured:stamp=time.perf_counter_ns()
            need(packed is not None,"missing prepared frontier")
            raw,length,tickets=packed
            first=tuple(t.request for t in tickets if t.local==0)
            need(len(first)==len(requests) and all(a is b for a,b in zip(first,requests)),"prepared frontier identity")
            if len(requests)==1 and not resident and not wide:
                r=requests[0]
                return (self.score_candidates(r.size,r.src,r.pred,list(r.vectors),r.ordinal),)
            d=self.d;t=time.perf_counter();count=len(tickets)
            if measured:self.stage_ns["validate_pack"]+=time.perf_counter_ns()-stamp
            if wide:
                from wide_frontier import WIDE
                need(self.wide_fixed and not resident and self.source_frame is None and not self.small_kernels,"wide fixed profile")
                variant=WIDE
            elif self.motion_trials:
                from motion_frontier import MOTION
                need(resident,"motion resident scope");variant=MOTION
            else:variant=RESIDENT if resident else FRONTIER
            kernel=self.resident_kernel if resident else self.frontier_kernel
            sizes=[ticket.request.size for ticket in tickets]
            variant,kernel=self._score_variant(variant,kernel,sizes)
            extra=(self.source_ptr,) if resident else ()
            token=self.transaction.begin(variant,raw,length,len(requests),count)
            if measured:
                data=self._timed_event(kernel,count,raw,length,extra,variant.block)
                stamp=time.perf_counter_ns()
            else:
                d.upload(self.ps[0],raw);d.memset(self.ps[1],255,length)
                d.invoke(kernel,count,variant.block,[*self.ps,U(count),*extra],self.stream)
                d.record(self.done,self.stream);d.event_sync(self.done)
                data=d.download(self.ps[1],length)
            out=self.decode_frontier(requests,packed,data)
            if measured:
                self.stage_ns["unmarshal"]+=time.perf_counter_ns()-stamp
                self.stage_count+=1
            self.transaction.complete(token,data)
            m=self.metrics;m["batches"]+=1;m["ac"]+=count;m["compact_batches"]+=1;m["compact_ac"]+=count
            self._count_small(variant,sizes)
            if resident:self.source_frame.completed(requests)
            if wide:
                m["wide_batches"]+=1;m["wide_groups"]+=len(requests);m["wide_ac"]+=count
                m["wide_max_grid"]=max(m["wide_max_grid"],count)
            m["frontier_batches"]+=1;m["frontier_groups"]+=len(requests);m["frontier_ac"]+=count;m["frontier_saved_launches"]+=len(requests)-1
            m["upload_bytes"]+=len(raw);m["download_bytes"]+=length;m["wall_ms"]+=(time.perf_counter()-t)*1000
            return tuple(out)
        except BaseException:
            self.failed=True
            if self.transaction is not None:self.transaction.poison()
            raise

    def decode_frontier(self,requests,packed,data):
        _,length,tickets=packed
        need(len(data)==length,"frontier output ABI")
        out=[];group=[]
        for i,ticket in enumerate(tickets):
            r=ticket.request;n=r.size;off=ticket.offset
            identity,e,sse=struct.unpack_from("<iii",data,off)
            need(identity==i and e>=0,"frontier ticket/status")
            if e:
                axis,v=divmod(e-1,64*4096);vec,rem=divmod(v,4096)
                stage,op=divmod(rem-1,128);op,comp=divmod(op,2)
                need(axis in (0,1) and 0<=vec<n and 2<=stage<=31 and sse==-1,"frontier failure")
                group.append(dict(ordinal=r.ordinal,status="NONCONFORMING_ARITHMETIC",axis=("row","column")[axis],vector=vec,stage=stage,operation=op,component=comp))
            else:
                need(0<=sse<=n*n*65025,"frontier SSE")
                group.append(dict(ordinal=r.ordinal,status="OK",recon=list(data[off+12:off+12+n*n]),sse=sse))
            if ticket.local+1==len(r.vectors):out.append(group);group=[]
            self.metrics["by_size"][n]+=1
        need(len(out)==len(requests) and not group,"frontier result grouping")
        return tuple(out)

    def close(self,primary=None):
        if self.closed:
            if primary is not None:raise primary
            raise RuntimeError("adaptive GPU session already closed")
        self.closed=True;d=self.d;errors=[]
        if d is not None:
            try:errors.extend(d.close())
            except BaseException as exc:errors.append(str(exc))
            if not d.context_destroyed:errors.append("context destruction unconfirmed")
        if self.transaction is not None:self.transaction.retire(d is not None and d.context_destroyed)
        if self.source_frame is not None:
            self.source_frame.failed|=self.failed
            self.source_frame.retire(d is not None and d.context_destroyed)
        if self.filters is not None:
            if self.filters.chain is not None or self.filters.publication is not None:errors.append("incomplete filter chain")
            self.filters.retire()
        if primary is not None:
            if d is None and hasattr(primary,"failure_receipt"):raise primary
            raise failure_receipt(primary,"adaptive_gpu",errors,quarantined=d is not None and not d.context_destroyed)
        if self.epoch.active is not None:errors.append("incomplete frame epoch")
        if self.partition_motion_gpu is not None and self.partition_motion_gpu.pair is not None:errors.append("incomplete partition motion pair")
        if self.wave is not None and self.wave.state!="ready":errors.append("incomplete score wave")
        if errors or self.failed:raise RuntimeError("adaptive GPU session failed: "+repr(errors))
        if self.stage_ns is not None:
            self.metrics["stage_timing"]=dict(count=self.stage_count,ns=self.stage_ns,
                device_interval_is_overlapping=True,scope="compact/frontier/resident score event path; host API times include blocking and instrumentation; frame upload separately in resident_source")
        resident=self.source_frame.report() if self.source_frame is not None else None
        if resident:self.metrics["upload_bytes"]+=resident["upload_bytes"]
        filters=self.filters.report() if self.filters else None
        if filters:
            self.metrics["upload_bytes"]+=filters["upload_bytes"];self.metrics["download_bytes"]+=filters["download_bytes"]
        motion=self.partition_motion_gpu.report() if self.partition_motion_gpu else None
        if motion:
            self.metrics["upload_bytes"]+=motion["upload_bytes"];self.metrics["download_bytes"]+=motion["download_bytes"]+motion.get("fractional",{}).get("download_bytes",0)
        allocated=sum(self.alloc_sizes)+(resident["capacity"] if resident else 0)+(filters["bytes"] if filters else 0)+(motion["bytes"] if motion else 0)
        return dict(profile="adaptive-ac-inverse",**self.metrics,**({"partition_motion_gpu":motion} if motion else {}),resident_source=resident,loop_filters=filters,hardware_profile=self.device_profile,
                    buffer_transaction=self.transaction.report(),frame_epoch=self.epoch.report(),score_scheduler=self.wave.report(),device_bytes=allocated,
                    scratch_bytes=self.scratch,device_plus_scratch=allocated+self.scratch,
                    launches=d.launches,context_destroyed=d.context_destroyed,cleanup_errors=errors)
