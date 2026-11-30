"""B03 developer host-to-device event adapter for finite synthetic sessions."""
import ctypes as C,hashlib,struct,sys
from pathlib import Path
from driver import Device,ApiError,bind,I,U,V,P,Z,D,failure_receipt
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'g06a'))
from scheduler import Scheduler
from primitives import fields,array,integer,require

class KernelParams(C.Structure):
    _fields_=[('func',V),('gridDimX',U),('gridDimY',U),('gridDimZ',U),('blockDimX',U),('blockDimY',U),('blockDimZ',U),('sharedMemBytes',U),('kernelParams',P(V)),('extra',P(V))]

def graph_wave(dev,jobs):
    lib=C.CDLL('libcuda.so.1');g=V();ex=V()
    create=bind(lib,'cuGraphCreate',[P(V),U]);destroy=bind(lib,'cuGraphDestroy',[V])
    add=bind(lib,'cuGraphAddKernelNode',[P(V),V,P(V),Z,P(KernelParams)])
    instantiate=bind(lib,'cuGraphInstantiateWithFlags',[P(V),V,C.c_ulonglong])
    launch=bind(lib,'cuGraphLaunch',[V,V]);release=bind(lib,'cuGraphExecDestroy',[V])
    fn=dev.function('payload');dev.guard_scratch(sum(dev.scratch_bound(fn,1,256) for j in jobs))
    create(C.byref(g),0)
    # Retain parameter storage through graph launch/completion.
    keep=[];primary=None;submitted=False;completed=False
    try:
        for j in jobs:
            args=[j['p'],j['o'],U(j['generation']),U(j['id']),U(j['epoch'])]
            ptrs=(V*len(args))(*(C.cast(C.byref(x),V) for x in args))
            params=KernelParams(fn,1,1,1,256,1,1,0,ptrs,None);node=V()
            add(C.byref(node),g,None,0,C.byref(params));keep.append((args,ptrs,params,node))
        instantiate(C.byref(ex),g,0)
        stream=dev.stream()
        submitted=True;launch(ex,stream)
        dev.launches+=1;dev.graph_launches+=1;dev.node_executions+=len(jobs)
        # Count actual graph launch separately from node executions.
        e=dev.event();dev.record(e,stream);dev.event_sync(e);completed=True
        for j in jobs:j['event']=e
    except BaseException as exc:
        primary=exc
        raise
    finally:
        # Do not release graph handles while submitted work may still be live.
        # The outer context teardown handles quarantined resources.
        errors=[]
        if not submitted or completed:
            for handle,action in ((ex,release),(g,destroy)):
                if handle.value:
                    try:action(handle)
                    except Exception as exc:errors.append(str(exc))
        if errors:
            print("GRAPH_CLEANUP_ERRORS "+repr(errors),file=sys.stderr)
            if primary is not None:primary.add_note("graph cleanup: "+repr(errors))
            else:raise RuntimeError("graph cleanup failed: "+repr(errors))

def session(dev,plan,words,mode='streams',fault='none',delivery='ascending'):
    require(mode in ('serial','streams','graph'))
    require(delivery in ('ascending','reverse'))
    require(fault in ('none','stale','cancel','suppressed','api_error'))
    require(plan['events']==[] and 'recovery' not in plan)
    s=Scheduler(plan)
    array(words,s.n,s.n)
    for values in words:
        for x in array(values,256,256):integer(x,0,2**32-1)
    trace=[];payloads=[];jobs={};graph_launches=0
    def event(k,i=None,g=None,expect='OK'):
        if s.ip>=plan['event_limit']:raise RuntimeError('adapter event cap')
        e=dict(kind=k,generation=s.g if g is None else g)
        if i is not None:e.update(frame=i,epoch=i+1)
        s.ip+=1;status=s.event(e)
        trace.append(dict(event=e,status=status,snapshot=s.snapshot()))
        if status!=expect:raise RuntimeError((e,status,expect))
    def receive(j):
        dev.event_sync(j['event'])
        raw=dev.download(j['o'],1036)
        if struct.unpack_from('<III',raw,1024)!=(s.g,j['id'],j['epoch']):raise RuntimeError('device identity mismatch')
        return raw[:1024]
    phase='initial';failure_frame=0
    try:
        phase='source';failure_frame=0
        for i in range(s.n):
            failure_frame=i;event('SOURCE',i)
        while s.mode=='NORMAL' and s.next_emit<s.n:
            ready=s.frontier()[:s.q['max_active_work']-s.active()]
            if mode=='serial':ready=ready[:1]
            if not ready:raise RuntimeError('empty ready wave')
            wave=[]
            # Bound all simultaneously live allocations and logical local/shared scratch for this wave.
            phase='wave_preflight';failure_frame=ready[0]
            dev.guard_scratch(len(ready)*dev.scratch_bound(dev.function('payload'),1,256),len(ready)*2060)
            for i in ready:
                phase='start';failure_frame=i;event('START',i)
                phase='allocate_upload';p,o=dev.reserve([1024,1036]);dev.upload(p,struct.pack('<256I',*words[i]));dev.memset(o,255,1036)
                j=dict(id=i,epoch=i+1,generation=s.g,p=p,o=o);jobs[i]=j;wave.append(j)
            # Synchronous Driver API host copies/memset can enqueue default-stream work.
            # Nonblocking streams do not inherit legacy default-stream dependencies.
            # Finish all input writes before any independent stream or graph starts.
            phase='input_fence';dev.sync()
            if mode!='graph':
                for j in wave:
                    i=j['id'];failure_frame=i;phase='stream_event_create';stream=dev.stream();e=dev.event()
                    phase='launch';dev.invoke(dev.function('payload'),1,256,[j['p'],j['o'],U(s.g),U(i),U(i+1)],stream)
                    phase='record';dev.record(e,stream);j['event']=e
            else:
                phase='graph_dispatch';failure_frame=ready[0];graph_wave(dev,wave);graph_launches+=1
            if fault=='api_error':
                phase='benign_api_error';failure_frame=ready[0]
                dev.getdev(C.byref(I()),-1)
                raise RuntimeError('expected benign CUDA error absent')
            if fault=='cancel':
                event('CANCEL',ready[0])
            elif fault=='suppressed':
                # Deliberately suppress delivery, not actual device completion.
                for _ in range(s.q['tick_limit']):event('TICK')
                for _ in range(s.q['drain_tick_limit']):event('TICK')
                assert s.mode=='QUARANTINED'
            if s.mode!='NORMAL':
                for j in wave:
                    failure_frame=j['id'];phase='drain_receive';receive(j);event('DRAIN',j['id'])
                event('CLOSE')
                break
            # Fault is stale message injection, not alteration of actual device output.
            if fault=='stale':
                event('PIXELS',ready[0],g=1 if s.g!=1 else 2,expect='STALE_ID')
                fault='none'
            # Ascending delivery for normal test, explicit reverse delivery in streams.
            for j in reversed(wave) if delivery=='reverse' else wave:
                failure_frame=j['id'];phase='receive';raw=receive(j);i=j['id']
                phase='readiness'
                payloads.append(dict(frame=i,generation=s.g,epoch=j['epoch'],sha256=hashlib.sha256(raw).hexdigest(),words=list(struct.unpack('<256I',raw))))
                for k in ('PIXELS','METADATA','PAYLOAD','WORK_DONE'):event(k,i)
            phase='ordered_publication'
            while s.next_publish<s.n and s.frames[s.next_publish]['status']=='COMPLETE':event('PUBLISH',s.next_publish)
            while s.next_emit<s.n and s.frames[s.next_emit]['status']=='PUBLISHED':
                i=s.next_emit;event('EMIT',i);event('RELEASE_OUTPUT',i)
        phase='close'
        if s.mode=='NORMAL':event('CLOSE')
        # Conservative physical allocation lifetime: until terminal session and verified completion.
        assert s.mode in ('SUCCESS','FAILED_DRAINED')
        phase='release'
        for j in jobs.values():
            failure_frame=j['id'];dev.release(j['o']);dev.release(j['p'])
        return dict(trace=trace,final=s.snapshot(),payloads=payloads,graph_launches=graph_launches,device_failure=None,cleanup_errors=[],context_destroyed=False)
    except Exception as exc:
        # Keep the accepted scheduler's event budget, and separate recovery from initial events.
        # An exhausted tape is closed by its epilogue, never by an extra initial event.
        original_snapshot=s.snapshot();diagnostic_errors=[];epilogue=None;recovery=[]
        if s.mode=='NORMAL' and s.ip<plan['event_limit']:
            try:event('FAIL',failure_frame)
            except Exception as secondary:diagnostic_errors.append(str(secondary))
        try:cleanup=dev.close()
        except Exception as secondary:
            cleanup=[str(secondary)];diagnostic_errors.append('close raised: '+str(secondary))
        destroyed=bool(getattr(dev,'context_destroyed',False))
        if destroyed and s.mode in ('ABORTING','QUARANTINED') and s.ip<plan['event_limit']:
            try:event('SESSION_DESTROYED')
            except Exception as secondary:diagnostic_errors.append(str(secondary))
        if s.mode not in ('SUCCESS','FAILED_DRAINED'):
            epilogue=s.epilogue()
            if destroyed and s.mode=='QUARANTINED':
                e=dict(kind='SESSION_DESTROYED',generation=s.g)
                rows=s.run_tape([e],16,recovery=True)
                recovery=[dict(event=e,**row) for row in rows]
                s.epilogue(False)
        result=dict(trace=trace,final=s.snapshot(),payloads=[],graph_launches=graph_launches,
                    device_failure=str(exc),cleanup_errors=cleanup,context_destroyed=destroyed)
        # Preserve the accepted exact benign-error response on the already tested path.
        if phase=='benign_api_error' and isinstance(exc,ApiError) and destroyed and not cleanup and not diagnostic_errors and epilogue is None:
            return result
        raise failure_receipt(exc,phase,cleanup,session=result,at_failure=original_snapshot,
                              epilogue=epilogue,recovery_events=recovery,
                              diagnostic_errors=diagnostic_errors,
                              cleanup_attempts=getattr(dev,'cleanup_attempts',[]),
                              quarantined=not destroyed or s.mode=='QUARANTINED',
                              exception_notes=getattr(exc,'__notes__',[]))
