"""Bounded matched ready-wave performance and cleanup fault injection."""
import ctypes as C,json,random,struct,time,statistics
from pathlib import Path
from driver import Device,compile_kernel,bind,ApiError,I,U,V,P,Z
from event_adapter import KernelParams
from test_event_adapter import plan
from event_adapter import session

def cleanup_test():
    # Mock only the cleanup API calls, preserving real Device.close implementation.
    d=Device.__new__(Device);d.closed=False;d.cleanup_errors=[];d.context_destroyed=False
    d.ctx=V(1);d.mod=V(2);d.events=[V(3)];d.streams=[V(4)];d.buffers=[(V(5),4)]
    calls=[]
    def f(name,fail=False):
        def run(*args):
            calls.append(name)
            if fail:raise ApiError(name+'=719')
        return run
    d.sync=f('sync');d.event_destroy=f('event_destroy');d.stream_destroy=f('stream_destroy');d.free=f('free',True);d.unload=f('unload',True);d.ctx_destroy=f('ctx_destroy')
    assert d.close()==['free=719','unload=719'] and d.context_destroyed
    assert calls==['sync','event_destroy','stream_destroy','free','unload','ctx_destroy']
    assert len(d.close())==2 and len(calls)==6
    d2=Device.__new__(Device);d2.closed=False;d2.cleanup_errors=[];d2.context_destroyed=False;d2.ctx=V(1);d2.mod=V();d2.events=[];d2.streams=[];d2.buffers=[(V(9),4)];d2.free=f('must_not_free')
    d2.sync=f('sync2',True);d2.ctx_destroy=f('destroy2',True)
    assert d2.close()==['sync2=719','destroy2=719'] and not d2.context_destroyed and 'must_not_free' not in calls
    print('CLEANUP_FAULT_INJECTION_PASS 2/2',flush=True)

def stats(v):return dict(min=min(v),median=statistics.median(v),max=max(v),samples=v)
def main():
    cleanup_test()
    cubin=compile_kernel(Path(__file__).with_name('kernels.cu').read_bytes())
    rng=random.Random(752);lib=C.CDLL('libcuda.so.1')
    create=bind(lib,'cuGraphCreate',[P(V),U]);destroy=bind(lib,'cuGraphDestroy',[V])
    add=bind(lib,'cuGraphAddKernelNode',[P(V),V,P(V),Z,P(KernelParams)])
    instantiate=bind(lib,'cuGraphInstantiateWithFlags',[P(V),V,C.c_ulonglong])
    launch=bind(lib,'cuGraphLaunch',[V,V]);release=bind(lib,'cuGraphExecDestroy',[V])
    with Device(cubin) as d:
        for width in (1,2,4,8):
            words=[[rng.getrandbits(32) for _ in range(256)] for _ in range(width)]
            jobs=[];g=V();ex=V();keep=[];fn=d.function('payload')
            d.guard_scratch(width*d.scratch_bound(fn,1,256),width*2060)
            for i,values in enumerate(words):
                p,o=d.reserve([1024,1036]);d.upload(p,struct.pack('<256I',*values));d.memset(o,255,1036)
                args=[p,o,U(17),U(i),U(i+1)];s=d.stream();e=d.event()
                exp=struct.pack('<259I',*[((v^((17<<16)|(i+1)))+i+j)&0xffffffff for j,v in enumerate(values)],17,i,i+1)
                jobs.append((p,o,args,s,e,exp))
            d.sync() # All input writes complete before nonblocking-stream launches.
            t=time.perf_counter_ns();create(C.byref(g),0)
            try:
                for _,_,args,_,_,_ in jobs:
                    ptrs=(V*len(args))(*(C.cast(C.byref(x),V) for x in args))
                    param=KernelParams(fn,1,1,1,256,1,1,0,ptrs,None);node=V()
                    add(C.byref(node),g,None,0,C.byref(param));keep.append((ptrs,param,node))
                instantiate(C.byref(ex),g,0);build=(time.perf_counter_ns()-t)/1000
                gs=d.stream();ge=d.event()
                def serial():
                    for _,_,args,s,e,_ in jobs:
                        d.invoke(fn,1,256,args,s);d.record(e,s);d.event_sync(e)
                def streams():
                    for _,_,args,s,e,_ in jobs:d.invoke(fn,1,256,args,s);d.record(e,s)
                    for _,_,_,_,e,_ in jobs:d.event_sync(e)
                def graph():
                    launch(ex,gs);d.launches+=1;d.graph_launches+=1;d.node_executions+=width
                    d.record(ge,gs);d.event_sync(ge)
                for mode,fun in [('serial',serial),('streams',streams),('graph_replay',graph)]:
                    fun();tim=[]
                    for _ in range(3):
                        t=time.perf_counter_ns()
                        for j in range(64):fun()
                        tim.append((time.perf_counter_ns()-t)/64000)
                        for _,o,_,_,_,expected in jobs:assert d.download(o,1036)==expected
                    print(json.dumps(dict(width=width,mode=mode,graph_build_us=build,host_us_per_wave=stats(tim),waves_per_repeat=64,words_per_wave=256*width)),flush=True)
                for mode in ('serial','streams','graph'):
                    p=plan(width,width);tim=[]
                    session(d,p,words,mode)
                    for _ in range(3):
                        t=time.perf_counter_ns();r=session(d,p,words,mode);tim.append((time.perf_counter_ns()-t)/1000)
                        assert r['final']['mode']=='SUCCESS' and len(r['payloads'])==width
                    print(json.dumps(dict(width=width,mode=mode,full_session_us=stats(tim),includes='allocation,transfer,dispatch,CPU trace,cleanup; excludes context/compile')),flush=True)
            finally:
                try:
                    if ex.value:release(ex)
                finally:destroy(g)
            for p,o,*_ in jobs:d.release(o);d.release(p)
        print(json.dumps(dict(launches=d.launches,node_executions=d.node_executions,graph_launches=d.graph_launches,peak_explicit_bytes=d.peak,scratch_bound=d.scratch_peak_bound)),flush=True)
    print('B03_MATCHED_WAVE_PASS')
if __name__=='__main__':main()
