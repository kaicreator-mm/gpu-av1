#!/usr/bin/env python3
"""Single bounded raw-input GPU candidate interface; no expected values or CPU fallback."""
import contextlib,json,sys
from pathlib import Path
from driver import Device,compile_kernel
from semantic import evaluate,x01_invalid,x03_invalid,Invalid,fields,array,integer,require
from candidate import parse
from scheduler import Scheduler,GraphError,CapacityError
from event_adapter import session

class LazyDevice:
    def __init__(self):self.dev=None
    def __call__(self):
        if self.dev is None:
            with contextlib.redirect_stdout(sys.stderr):
                binary=compile_kernel(Path(__file__).with_name('kernels.cu').read_bytes())
            self.dev=Device(binary)
        return self.dev
    def close(self):
        if self.dev is None:
            print(json.dumps(dict(launches=0,device_initialized=False)),file=sys.stderr);return []
        d=self.dev;errors=d.close()
        print(json.dumps(dict(launches=d.launches,node_executions=d.node_executions,graph_launches=d.graph_launches,
              explicit_peak_device_bytes=d.peak,scratch_peak_bound=d.scratch_peak_bound,pinned_bytes=0,
              device_initialized=True,context_destroyed=d.context_destroyed,cleanup_errors=errors)),file=sys.stderr)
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
    return dict(admission='ACCEPTED',**session(device(),p,q['words'],q['mode'],q['fault'],q.get('delivery','ascending')))

def main():
    if len(sys.argv)!=2 or sys.argv[1] not in ('B01-serial','B01-cta','B02','B03'):return 2
    lane=sys.argv[1];cap=65536 if lane=='B03' else 2*1024*1024;depth=12 if lane=='B03' else 16
    d=LazyDevice();result=None;failure=None
    try:
        try:q=parse(sys.stdin.buffer.read(cap+1),cap,depth)
        except (Invalid,UnicodeError,json.JSONDecodeError,RecursionError,ValueError):
            result=x01_invalid() if lane.startswith('B01') else x03_invalid() if lane=='B02' else dict(admission='INVALID_REQUEST')
        else:
            if lane=='B03':result=b03(q,d)
            else:result=evaluate('X01-A' if lane.startswith('B01') else 'X03-A',q,d,'metric_serial' if lane=='B01-serial' else 'metric_cta')
    except Exception as e:
        failure=f'{type(e).__name__}: {e}'
    finally:
        cleanup=d.close()
    if failure or cleanup:
        print(json.dumps(dict(process_failure=failure,cleanup_errors=cleanup)),file=sys.stderr);return 1
    print(json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False))
    return 1 if lane=='B03' and result.get('device_failure') else 0
if __name__=='__main__':raise SystemExit(main())
