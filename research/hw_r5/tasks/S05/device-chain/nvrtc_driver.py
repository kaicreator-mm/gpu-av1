"""NVRTC/Driver API bounded research harness. No CPU fallback."""
import ctypes as C
import hashlib, json, time, statistics, sys
from pathlib import Path
I=C.c_int; U=C.c_uint; V=C.c_void_p; P=C.POINTER; Z=C.c_size_t; D=C.c_uint64; S=C.c_char_p; F=C.c_float
CAP=128*1024*1024

class ApiError(RuntimeError):pass
def bind(lib,name,types):
    f=getattr(lib,name);f.argtypes=types;f.restype=I
    def call(*a):
        rc=f(*a)
        if rc:raise ApiError(f"{name}={rc}")
    call.__name__=name
    return call

def failure_receipt(exc,phase,errors=(),**details):
    # Keep the first exception object, type and message; structured diagnostics travel with it.
    exc.failure_receipt=dict(phase=phase,primary=str(exc),primary_type=type(exc).__name__,
                             cleanup_errors=list(errors),**details)
    return exc

def compile_kernel(source):
    n=C.CDLL('libnvrtc.so.12');p=V();primary=None;errors=[];data=None;phase='nvrtc_version'
    def call(name,types,*a):bind(n,name,types)(*a)
    try:
        major=I();minor=I();call('nvrtcVersion',[P(I),P(I)],C.byref(major),C.byref(minor))
        if (major.value,minor.value)!=(12,4):raise RuntimeError('unexpected NVRTC version')
        phase='nvrtc_create';call('nvrtcCreateProgram',[P(V),S,S,I,P(S),P(S)],C.byref(p),source,b'kernels.cu',0,None,None)
        flags=(S*3)(b'--gpu-architecture=sm_70',b'--std=c++17',b'--generate-line-info')
        phase='nvrtc_compile'
        try:call('nvrtcCompileProgram',[V,I,P(S)],p,3,flags)
        except Exception as exc:primary=exc
        try:
            size=Z();call('nvrtcGetProgramLogSize',[V,P(Z)],p,C.byref(size));log=C.create_string_buffer(size.value)
            call('nvrtcGetProgramLog',[V,V],p,log)
            print('COMPILE_LOG',log.value.decode(errors='replace'),file=sys.stderr)
        except Exception as exc:
            if primary is None:primary=exc;phase='nvrtc_log'
            else:errors.append(str(exc))
        if primary is None:
            phase='nvrtc_cubin'
            size=Z();call('nvrtcGetCUBINSize',[V,P(Z)],p,C.byref(size));buf=C.create_string_buffer(size.value);call('nvrtcGetCUBIN',[V,V],p,buf);data=buf.raw
    except Exception as exc:
        if primary is None:primary=exc
        else:errors.append(str(exc))
    created=bool(p.value);destroyed=False
    if created:
        try:call('nvrtcDestroyProgram',[P(V)],C.byref(p));destroyed=True
        except Exception as exc:
            if primary is None:primary=exc;phase='nvrtc_destroy'
            else:errors.append(str(exc))
    if primary is not None:
        raise failure_receipt(primary,phase,errors,program_handle_observed=created,
                              program_destroyed=destroyed,quarantined=created and not destroyed)
    print(json.dumps(dict(nvrtc='12.4',source_sha256=hashlib.sha256(source).hexdigest(),cubin_sha256=hashlib.sha256(data).hexdigest(),cubin_bytes=len(data))),flush=True)
    return data

class Device:
    def __init__(self,cubin):
        lib=C.CDLL('libcuda.so.1')
        specs={
            'init':('cuInit',[U]),'getdev':('cuDeviceGet',[P(I),I]),'attr':('cuDeviceGetAttribute',[P(I),I,I]),
            'ctx_create':('cuCtxCreate_v2',[P(V),U,I]),'ctx_destroy':('cuCtxDestroy_v2',[V]),
            'load':('cuModuleLoadData',[P(V),V]),'unload':('cuModuleUnload',[V]),'getfn':('cuModuleGetFunction',[P(V),V,S]),'func_attr':('cuFuncGetAttribute',[P(I),I,V]),
            'alloc':('cuMemAlloc_v2',[P(D),Z]),'free':('cuMemFree_v2',[D]),'h2d':('cuMemcpyHtoD_v2',[D,V,Z]),'d2h':('cuMemcpyDtoH_v2',[V,D,Z]),
            'memset':('cuMemsetD8_v2',[D,C.c_ubyte,Z]),'launch':('cuLaunchKernel',[V,U,U,U,U,U,U,U,V,P(V),P(V)]),
            'sync':('cuCtxSynchronize',[]),'stream_create':('cuStreamCreate',[P(V),U]),'stream_destroy':('cuStreamDestroy_v2',[V]),
            'event_create':('cuEventCreate',[P(V),U]),'event_destroy':('cuEventDestroy_v2',[V]),'record':('cuEventRecord',[V,V]),
            'event_sync':('cuEventSynchronize',[V]),'elapsed':('cuEventElapsedTime',[P(F),V,V])}
        for k,(n,t) in specs.items():setattr(self,k,bind(lib,n,t))
        self.ctx=V();self.mod=V();self.buffers=[];self.streams=[];self.events=[];self.bytes=0;self.peak=0;self.launches=0;self.closed=False;self.context_destroyed=False;self.cleanup_errors=[];self.node_executions=0;self.graph_launches=0;self.scratch_peak_bound=0
        self.context_create_attempted=False;self.context_created=False;self.cleanup_attempts=[]
        phase='device_preflight'
        try:
            self.init(0);dev=I();self.getdev(C.byref(dev),0);a=I();b=I();self.attr(C.byref(a),75,dev);self.attr(C.byref(b),76,dev)
            if (a.value,b.value)!=(7,0):raise RuntimeError('expected sm70')
            self.hardware_profile={"schema":"hw-r2.cuda.v1","source":"driver_attributes","physical":True,
                "capabilities":["sm70"],"compute_capability":[a.value,b.value]}
            # CUDA Driver attribute IDs: maximum threads per block,
            # warp size, SM count, shared memory per block, L2 bytes,
            # async engine count, max threads per SM.
            for key,code in (("max_threads_per_block",1),("warp_size",10),("sm_count",16),
                             ("shared_bytes_per_block",8),("l2_bytes",38),("async_engines",40),
                             ("max_threads_per_sm",39)):
                value=I();self.attr(C.byref(value),code,dev)
                self.hardware_profile[key]=value.value
            if self.hardware_profile["warp_size"]!=32 or self.hardware_profile["max_threads_per_block"]<64 or self.hardware_profile["sm_count"]<=0:
                raise RuntimeError("SM70 resource profile")
            phase='context_create';self.context_create_attempted=True
            self.ctx_create(C.byref(self.ctx),0,dev);self.context_created=True
            phase='module_load';buf=C.create_string_buffer(cubin);self.load(C.byref(self.mod),buf)
        except Exception as exc:
            observed=bool(self.ctx.value)
            errors=self.close()
            raise failure_receipt(exc,phase,errors,context_create_attempted=self.context_create_attempted,
                context_created=self.context_created,context_handle_observed=observed,
                context_destroyed=self.context_destroyed,cleanup_attempts=self.cleanup_attempts[:],
                quarantined=self.context_create_attempted and not self.context_destroyed)
    def __enter__(self):return self
    def __exit__(self,t,v,tb):
        errors=self.close()
        if errors:
            print(json.dumps(dict(cleanup_errors=errors)),file=sys.stderr)
            if t is None:raise RuntimeError('cleanup failure')
    def close(self):
        if self.closed:return self.cleanup_errors[:]
        self.closed=True;errors=[];self.cleanup_attempts=[]
        def attempt(f,*a):
            name=getattr(f,'__name__','api')
            try:f(*a);self.cleanup_attempts.append(dict(api=name,ok=True));return True
            except Exception as e:
                errors.append(str(e));self.cleanup_attempts.append(dict(api=name,ok=False,error=str(e)));return False
        if self.ctx.value:
            drained=attempt(self.sync)
            # If completion is unknown, retain allocations and handles until context teardown.
            # A failed synchronization is never evidence of a safe individual release.
            if drained:
                # Optional async provider owns pinned host buffers until
                # context synchronization proves every DMA has stopped.
                for ptr,size in reversed(getattr(self,"pinned_buffers",[])):
                    attempt(self.pinned_free,ptr)
                for e in reversed(self.events):attempt(self.event_destroy,e)
                for s in reversed(self.streams):attempt(self.stream_destroy,s)
                for p,n in reversed(self.buffers):attempt(self.free,p)
                if self.mod.value:attempt(self.unload,self.mod)
            self.context_destroyed=attempt(self.ctx_destroy,self.ctx)
            if not drained and getattr(self,"pinned_buffers",[]):
                # No individual host allocation is freed on ambiguous
                # completion. Process isolation is the final quarantine.
                errors.append("pinned host DMA completion unconfirmed; quarantined until process exit")
        self.cleanup_errors=errors[:]
        return errors
    def reserve(self,sizes):
        if self.closed:raise RuntimeError('closed device cannot be reused')
        if any(type(n) is not int or n<=0 for n in sizes) or sum(sizes)+self.bytes>CAP:raise ValueError('device cap')
        result=[]
        for n in sizes:
            p=D();self.alloc(C.byref(p),n);self.buffers.append((p,n));self.bytes+=n;self.peak=max(self.peak,self.bytes);result.append(p)
        return result
    def release(self,p):
        if self.closed:raise RuntimeError('closed device cannot be reused')
        n=next(n for q,n in self.buffers if q is p)
        self.free(p);self.buffers=[x for x in self.buffers if x[0] is not p];self.bytes-=n
    def transfer_bound(self,p,n):
        if self.closed:raise RuntimeError('closed device cannot be reused')
        capacity=next((size for q,size in self.buffers if q is p),0)
        if type(n) is not int or not 0<n<=capacity:raise ValueError('device transfer ownership/bound')
    def upload(self,p,data):
        self.transfer_bound(p,len(data))
        buf=C.create_string_buffer(data);self.h2d(p,buf,len(data))
    def download(self,p,n):
        self.transfer_bound(p,n)
        buf=C.create_string_buffer(n);self.d2h(buf,p,n);return buf.raw
    def function(self,name):
        if self.closed:raise RuntimeError('closed device cannot be reused')
        f=V();self.getfn(C.byref(f),self.mod,name.encode());return f
    def stream(self):
        if self.closed:raise RuntimeError('closed device cannot be reused')
        s=V();self.stream_create(C.byref(s),1);self.streams.append(s);return s
    def event(self):
        if self.closed:raise RuntimeError('closed device cannot be reused')
        e=V();self.event_create(C.byref(e),0);self.events.append(e);return e
    def scratch_bound(self,f,grid,block):
        local=I();shared=I();self.func_attr(C.byref(local),3,f);self.func_attr(C.byref(shared),1,f)
        if local.value<0 or shared.value<0:raise RuntimeError('negative kernel resource attribute')
        return grid*(block*local.value+shared.value)
    def guard_scratch(self,bound,extra=0):
        if self.closed:raise RuntimeError('closed device cannot be reused')
        if bound<0 or extra<0 or self.bytes+extra+bound>CAP:raise ValueError('aggregate device scratch cap')
        self.scratch_peak_bound=max(self.scratch_peak_bound,self.bytes+extra+bound)
    def invoke(self,f,grid,block,args,stream=None):
        if self.closed:raise RuntimeError('closed device cannot be reused')
        self.guard_scratch(self.scratch_bound(f,grid,block))
        a=(V*len(args))(*(C.cast(C.byref(x),V) for x in args))
        self.launch(f,grid,1,1,block,1,1,0,stream,a,None);self.launches+=1;self.node_executions+=1
    def prepare_serial_pair(self,f,grid,block,inp,out):
        """Fixed single-context transaction on the legacy default stream.

        H2D, memset, launch, blocking D2H use the same stream order.
        D2H completion replaces explicit event record/synchronize; keep
        output sentinel and strict cap/ownership checks. Cached params
        and scratch attributes are valid for this fixed module/launch.
        """
        if self.closed or grid not in (1,2) or block!=64 or inp is out:
            raise ValueError("serial pair launch profile")
        def capacity(ptr):
            return next((n for p,n in self.buffers if p is ptr),0)
        ic,oc=capacity(inp),capacity(out)
        if not ic or not oc:raise ValueError("serial pair buffer ownership")
        scratch=self.scratch_bound(f,grid,block);self.guard_scratch(scratch)
        args=[inp,out,U(grid)]
        params=(V*len(args))(*(C.cast(C.byref(x),V) for x in args))
        def execute(raw,length):
            if self.closed or capacity(inp)!=ic or capacity(out)!=oc:
                raise RuntimeError("serial pair allocation no longer valid")
            if type(raw) is not bytes or not 0<len(raw)<=ic or type(length) is not int or not 0<length<=oc:
                raise ValueError("serial pair transfer bounds")
            self.guard_scratch(scratch)
            # The args list keeps all ctypes argument storage alive.
            if args[2].value!=grid:raise RuntimeError("serial pair launch identity")
            self.upload(inp,raw)
            self.memset(out,255,length)
            self.launch(f,grid,1,1,block,1,1,0,None,params,None)
            self.launches+=1;self.node_executions+=1
            return self.download(out,length)
        return execute

    def compute(self,name,inputs,outsize,count,block,grid,extra=(),repeats=3):
        if count<=0 or repeats not in (0,3):raise ValueError('work/repeat bound')
        f=self.function(name);self.guard_scratch(self.scratch_bound(f,grid,block),sum(map(len,inputs))+outsize)
        ps=self.reserve([len(x) for x in inputs]+[outsize]);out=ps[-1]
        t=time.perf_counter_ns()
        for p,x in zip(ps,inputs):self.upload(p,x)
        self.memset(out,0xff,outsize)
        a,b=self.event(),self.event()
        args=[*ps,U(count),*extra]
        def execute():
            self.record(a,None);self.invoke(f,grid,block,args);self.record(b,None);self.event_sync(b)
            ms=F();self.elapsed(C.byref(ms),a,b);return ms.value
        if repeats:
            execute();samples=[execute() for _ in range(repeats)]
        else:samples=[execute()]
        result=self.download(out,outsize);wall=(time.perf_counter_ns()-t)/1e6
        for p in reversed(ps):self.release(p)
        for e in (a,b):self.event_destroy(e);self.events=[x for x in self.events if x is not e]
        return result,dict(kernel_ms=samples,median_ms=statistics.median(samples),wall_ms_including_launches=wall,measured_repeats=len(samples),bytes_in=sum(map(len,inputs)),bytes_out=outsize)
