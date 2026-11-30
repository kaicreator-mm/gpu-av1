"""Real CLI cases plus safe host API fault injection; no hidden evaluation."""
import json,subprocess,sys,copy,io,contextlib
from pathlib import Path
from unittest.mock import patch
from test_resident import build,expected
import run_resident as cli
from driver import ApiError,failure_receipt
def call(raw):
    p=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('run_resident.py'))],input=raw,capture_output=True,timeout=20)
    rows=[json.loads(l) for l in p.stderr.decode().splitlines() if l.startswith('{')]
    return p,rows
def main():
    q=build(4);p,rows=call(json.dumps(q).encode());assert p.returncode==0 and json.loads(p.stdout)['results']==expected(q)
    assert rows[-1]['plane_uploads']==1 and rows[-1]['context_destroyed'] and rows[-1]['launches']==2
    q=build(1);p,rows=call(json.dumps(q).encode());assert p.returncode==0 and rows[-1]['launches']==rows[-1]['plane_uploads']==0 and not rows[-1]['device_initialized']
    q['requests'][0]['candidates']=[[0,0,0]];p,rows=call(json.dumps(q).encode());assert p.returncode==0 and rows[-1]['scans']['admitted']['launches']==0 and rows[-1]['scans']['order']['launches']==1
    for raw in (b'{"x":1,"x":2}',b'{"x":NaN}',b'null',b'\xff',b'{}',b'['*17+b'0'+b']'*17):
        p,rows=call(raw);assert p.returncode==0 and json.loads(p.stdout)=={'admission':'INVALID_REQUEST'} and rows[-1]['launches']==0
    # Inject partial initialization failure (already accepted driver contract), then execution failure + cleanup.
    q=build(3);raw=json.dumps(q).encode()
    def mocked(enter,run=None):
        stdin=type('In',(),{'buffer':io.BytesIO(raw)})();out=io.StringIO();err=io.StringIO()
        with patch.object(sys,'stdin',stdin),patch.object(cli,'compile_kernel',return_value=b'fake'),patch.object(cli,'Device',side_effect=enter),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):
            if run:
                with patch.object(cli,'device_eval',side_effect=run):rc=cli.main()
            else:rc=cli.main()
        assert rc==1 and not out.getvalue()
        return json.loads(err.getvalue().splitlines()[-1])
    exc=ApiError('cuModuleLoadData=999')
    failure_receipt(exc,'module_load',['cuCtxDestroy_v2=719'],context_created=True,context_destroyed=False,quarantined=True)
    r=mocked(exc);assert r['failure_receipt']['primary']==str(exc) and r['failure_receipt']['cleanup_errors']==['cuCtxDestroy_v2=719'] and r['failure_receipt']['quarantined']
    class D:
        launches=1;peak=10;scratch_peak_bound=10;context_destroyed=False;cleanup_attempts=[dict(api='destroy',ok=False)]
        def close(self):return ['cuCtxDestroy_v2=719']
    r=mocked(lambda _:D(),ApiError('cuEventSynchronize=719'))
    assert r['failure_receipt']['primary']=='cuEventSynchronize=719' and r['failure_receipt']['final_cleanup_errors']==['cuCtxDestroy_v2=719'] and r['device']['quarantined']
    print('C01_CLI_PASS 9 actual cases; 2 mock failure receipts',flush=True)
if __name__=='__main__':main()
