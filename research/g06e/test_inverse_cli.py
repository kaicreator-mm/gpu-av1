"""Actual bounded inverse CLI and mock failure sentinel controls."""
import sys,subprocess,json,copy,contextlib,io
from pathlib import Path
from unittest.mock import patch
import inverse_cli as m
import inverse_scalar as s
from test_inverse import block
from driver import ApiError,failure_receipt
def main():
    a=[block(4,1,0,1),block(64,128,1,1023),block(32,255,2,coeff=[1023]*1024)]
    raw=json.dumps(dict(blocks=a)).encode()
    def run(b):return subprocess.run([sys.executable,'-B',str(Path(m.__file__))],input=b,capture_output=True,timeout=20)
    device='--cpu-only' not in sys.argv
    if device:
        p=run(raw);assert p.returncode==0,p.stderr[-1000:];assert json.loads(p.stdout)['blocks']==[s.inverse(x) for x in a]
        d=[json.loads(x) for x in p.stderr.decode().splitlines() if x.startswith('{')][-1];assert d['launches']==1 and d['context_destroyed'] and not d['cleanup_errors']
    bad=[b'{}',b'{"blocks":[]}',b'{"blocks":1,"blocks":2}',b'{"blocks":NaN}',b'\xff',b'['*17+b'1'+b']'*17]
    for k,v in [('size',True),('size',3),('qindex',0),('ordinal',-1),('coeff',[0]*15),('prediction',[0]*17),('coeff',[1024]*16),('prediction',[256]*16)]:
        x=copy.deepcopy(a[0]);x[k]=v;bad.append(json.dumps(dict(blocks=[x])).encode())
    bad.append(json.dumps(dict(blocks=[a[0],a[0]])).encode())
    for b in bad:
        p=run(b);assert p.returncode==0 and json.loads(p.stdout)=={'admission':'INVALID_REQUEST'} and json.loads(p.stderr)['launches']==0
    class D:
        context_destroyed=False;launches=1
        def close(self):return ['destroy=719','unload=999']
    cases=0
    for phase in ('compile','initialize','execution'):
        for e in (MemoryError(),RuntimeError(),RuntimeError('primary')):
            sin=type('In',(),{'buffer':io.BytesIO(raw)})();out=io.StringIO();err=io.StringIO()
            def compile(*a):
                if phase=='compile':raise e
                return b'fake'
            def init(*a):
                if phase=='initialize':raise failure_receipt(e,'module_load',['destroy=719'],context_destroyed=False,quarantined=True)
                return D()
            with patch.object(sys,'stdin',sin),patch.object(m,'compile_kernel',side_effect=compile),patch.object(m,'Device',side_effect=init),patch.object(m,'run_device',side_effect=e),contextlib.redirect_stdout(out),contextlib.redirect_stderr(err):rc=m.main()
            assert rc==1 and not out.getvalue()
            x=json.loads(err.getvalue());r=x['failure_receipt'];assert r['primary']==str(e) and r['primary_type']==type(e).__name__
            assert x['quarantined']==(phase!='compile')
            if phase=='execution':assert r['final_cleanup_errors']==['destroy=719','unload=999']
            cases+=1
    print('E01_CLI_PASS',len(bad)+int(device),'actual CLI cases; device='+str(device)+';',cases,'mock cases')
if __name__=='__main__':main()
