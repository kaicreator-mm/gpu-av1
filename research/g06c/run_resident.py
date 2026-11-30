"""C01 bounded raw JSON CLI. Successful stdout is one JSON value; diagnostics stderr."""
import contextlib,json,sys
from pathlib import Path
from resident import Device,compile_kernel,validate,parse,Invalid,MAX_INPUT,device_eval,evaluate
def main():
    try:v=validate(parse(sys.stdin.buffer.read(MAX_INPUT+1),MAX_INPUT,16))
    except (Invalid,UnicodeError,ValueError,RecursionError):
        print('{"admission":"INVALID_REQUEST"}')
        print('{"launches":0,"plane_uploads":0,"device_initialized":false}',file=sys.stderr);return 0
    d=None;result=None;failure=None;receipt=None;diag={}
    phase='prepare'
    try:
        if not any(r['order'] for r in v['requests']):
            result,_=evaluate(v,None);diag=dict(launches=0,plane_uploads=0,device_initialized=False)
        else:
            phase='compile'
            with contextlib.redirect_stdout(sys.stderr):binary=compile_kernel(Path(__file__).with_name('gather.cu').read_bytes())
            phase='initialize';d=Device(binary)
            phase='execution';result,diag=device_eval(v,d)
    except Exception as exc:
        failure=exc;receipt=getattr(exc,'failure_receipt',dict(phase=phase,primary=str(exc),primary_type=type(exc).__name__,cleanup_errors=[]))
    cleanup=[]
    if d is not None:
        try:cleanup=d.close()
        except Exception as exc:
            cleanup=[str(exc)]
            if failure is None:
                failure=exc;receipt=dict(phase='cleanup',primary=str(exc),primary_type=type(exc).__name__,cleanup_errors=cleanup[:])
        diag.update(launches=d.launches,device_initialized=True,explicit_peak_device_bytes=d.peak,scratch_peak_bound=d.scratch_peak_bound,
            pinned_bytes=0,context_destroyed=d.context_destroyed,quarantined=not d.context_destroyed,cleanup_attempts=d.cleanup_attempts,cleanup_errors=cleanup)
    if failure is not None or cleanup:
        if receipt is None:receipt=dict(phase='cleanup',primary=cleanup[0],primary_type='CleanupError',cleanup_errors=cleanup[:])
        receipt['final_cleanup_errors']=cleanup
        print(json.dumps(dict(process_failure=receipt['primary'],process_failure_type=receipt['primary_type'],failure_receipt=receipt,device=diag)),file=sys.stderr);return 1
    print(json.dumps(diag,sort_keys=True),file=sys.stderr)
    print(json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False));return 0
if __name__=='__main__':raise SystemExit(main())
