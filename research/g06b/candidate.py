#!/usr/bin/env python3
"""Single bounded raw-input GPU candidate interface; no expected values or CPU fallback."""
import contextlib,json,sys
from pathlib import Path
from driver import Device,compile_kernel,failure_receipt
from semantic import evaluate,x01_invalid,x03_invalid,Invalid,fields,array,integer,require
from candidate import parse
from scheduler import Scheduler,GraphError,CapacityError
from event_adapter import session

class LazyDevice:
    def __init__(self):self.dev=None;self.init_failure=None
    def __call__(self):
        if self.dev is None:
            if self.init_failure is not None:raise RuntimeError('failed initialization cannot be retried')
            try:
                with contextlib.redirect_stdout(sys.stderr):
                    binary=compile_kernel(Path(__file__).with_name('kernels.cu').read_bytes())
                self.dev=Device(binary)
            except Exception as exc:
                self.init_failure=getattr(exc,'failure_receipt',dict(phase='initialization',primary=str(exc),primary_type=type(exc).__name__,cleanup_errors=[]))
                raise
        return self.dev
    def close(self):
        if self.dev is None:
            f=self.init_failure
            if f is None:
                print(json.dumps(dict(launches=0,device_initialized=False)),file=sys.stderr);return []
            print(json.dumps(dict(launches=0,device_initialized=f.get('context_created',False),
                context_handle_observed=f.get('context_handle_observed',False),
                context_destroyed=f.get('context_destroyed',False),
                initialization_failure=f,cleanup_errors=f['cleanup_errors'],
                quarantined=f.get('quarantined',False))),file=sys.stderr)
            return f['cleanup_errors'][:]
        d=self.dev;errors=d.close()
        print(json.dumps(dict(launches=d.launches,node_executions=d.node_executions,graph_launches=d.graph_launches,
              explicit_peak_device_bytes=d.peak,scratch_peak_bound=d.scratch_peak_bound,pinned_bytes=0,
              device_initialized=True,context_destroyed=d.context_destroyed,cleanup_errors=errors,
              cleanup_attempts=d.cleanup_attempts,quarantined=not d.context_destroyed)),file=sys.stderr)
        return errors

def b03(q,device):
    try:
        fields(q,('plan','words','mode','fault'),('delivery',))
        require(q.get('delivery','ascending') in ('ascending','reverse'))
        require(q['mode'] in ('serial','streams','graph') and q['fault'] in ('none','stale','cancel','suppressed','api_error'))
        p=q['plan'];require(type(p) is dict and p.get('events')==[] and 'recovery' not in p)
        s=Scheduler(p)
        for w in array(q['words'],s.n,s.n):
            for x in array(w,256,256):integer(x,0,2**32-1)
    except Invalid:return dict(admission='INVALID_REQUEST')
    except GraphError:return dict(admission='INVALID_GRAPH')
    except CapacityError:return dict(admission='CAPACITY')
    try:dev=device()
    except Exception as exc:
        # Admission succeeded, but no START was issued. Record the initial lease state and
        # bounded failure transition without claiming successful initialization or work.
        initial=s.snapshot();e=dict(kind='FAIL',generation=s.g,frame=0,epoch=1)
        rows=s.run_tape([e],p['event_limit']);epi=s.epilogue()
        prior=getattr(exc,'failure_receipt',dict(phase='initialization',primary=str(exc),cleanup_errors=[]))
        prior['session']=dict(trace=[dict(event=e,**row) for row in rows],final=s.snapshot(),payloads=[],
            graph_launches=0,device_failure=str(exc),cleanup_errors=prior['cleanup_errors'],
            context_destroyed=prior.get('context_destroyed',False))
        prior['at_failure']=initial;prior['epilogue']=epi
        exc.failure_receipt=prior
        raise
    return dict(admission='ACCEPTED',**session(dev,p,q['words'],q['mode'],q['fault'],q.get('delivery','ascending')))

def main():
    if len(sys.argv)!=2 or sys.argv[1] not in ('B01-serial','B01-cta','B02','B03'):return 2
    lane=sys.argv[1];cap=65536 if lane=='B03' else 2*1024*1024;depth=12 if lane=='B03' else 16
    d=LazyDevice();result=None;failure=None;receipt=None
    try:
        try:q=parse(sys.stdin.buffer.read(cap+1),cap,depth)
        except (Invalid,UnicodeError,json.JSONDecodeError,RecursionError,ValueError):
            result=x01_invalid() if lane.startswith('B01') else x03_invalid() if lane=='B02' else dict(admission='INVALID_REQUEST')
        else:
            if lane=='B03':result=b03(q,d)
            else:result=evaluate('X01-A' if lane.startswith('B01') else 'X03-A',q,d,'metric_serial' if lane=='B01-serial' else 'metric_cta')
    except Exception as e:
        failure=f'{type(e).__name__}: {e}'
        receipt=getattr(e,'failure_receipt',dict(primary=str(e),primary_type=type(e).__name__,phase='execution',cleanup_errors=[],exception_notes=getattr(e,'__notes__',[])))
    finally:
        try:cleanup=d.close()
        except Exception as exc:cleanup=[str(exc)]
    if failure or cleanup or (lane=='B03' and result and result.get('device_failure') and result.get('cleanup_errors')):
        if receipt is None:
            receipt=dict(primary=(result or {}).get('device_failure') or (cleanup[0] if cleanup else 'device failure'),
                         phase='cleanup',cleanup_errors=cleanup)
        if lane=='B03' and result is not None:receipt.setdefault('session',result)
        # Never discard original failure / trace even if teardown itself fails.
        receipt['final_cleanup_errors']=cleanup
        print(json.dumps(dict(process_failure=failure or receipt['primary'],cleanup_errors=cleanup,
                              failure_receipt=receipt),sort_keys=True),file=sys.stderr);return 1
    print(json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False))
    return 1 if lane=='B03' and result.get('device_failure') else 0
if __name__=='__main__':raise SystemExit(main())
