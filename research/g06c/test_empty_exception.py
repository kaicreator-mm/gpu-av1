"""C01 local host failure sentinel regression; no hidden oracle."""
import contextlib,io,json,sys
from unittest.mock import patch
from test_resident import build
import run_resident as cli
from driver import ApiError
class D:
    launches=1;peak=10;scratch_peak_bound=10;context_destroyed=True;cleanup_attempts=[]
    def __init__(self,cleanup):self.cleanup=cleanup;self.context_destroyed=not cleanup
    def close(self):
        if isinstance(self.cleanup,Exception):raise self.cleanup
        return self.cleanup
def main():
    raw=json.dumps(build(4)).encode();n=0
    for phase in ('compile','initialize','execution'):
        for exc in (MemoryError(),RuntimeError(),RuntimeError('first')):
            for cleanup in ([],['destroy=719','unload=999']):
                if phase!='execution' and cleanup:continue
                d=D(cleanup);stdin=type('In',(),{'buffer':io.BytesIO(raw)})();out=io.StringIO();err=io.StringIO()
                def compile(*a):
                    if phase=='compile':raise exc
                    return b'fake'
                def init(*a):
                    if phase=='initialize':raise exc
                    return d
                with patch.object(sys,'stdin',stdin),patch.object(cli,'compile_kernel',side_effect=compile),patch.object(cli,'Device',side_effect=init),patch.object(cli,'device_eval',side_effect=exc),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
                    rc=cli.main()
                assert rc==1 and not out.getvalue()
                x=json.loads(err.getvalue());f=x['failure_receipt']
                assert x['process_failure']==f['primary']==str(exc) and x['process_failure_type']==f['primary_type']==type(exc).__name__
                assert f['phase']==phase and f['final_cleanup_errors']==cleanup
                if phase=='execution':assert x['device']['quarantined']==bool(cleanup)
                n+=1
    print('C01_EMPTY_EXCEPTION_PASS',n,flush=True)
if __name__=='__main__':main()
