"""Developer targeted P1 regression. Only API boundaries mocked; no device correctness claim."""
import contextlib,io,importlib.util,json,struct,sys
from pathlib import Path
from unittest.mock import patch
import driver as dr
import event_adapter as ea
from test_event_adapter import plan
from bench_event import cleanup_test
from driver import ApiError,V
from scheduler import Scheduler

def cli_module():
    spec=importlib.util.spec_from_file_location('gpu_cli_under_test',Path(__file__).with_name('candidate.py'))
    m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m);return m

def raises(f):
    try:f()
    except Exception as e:return e
    raise AssertionError('expected error')

def initialization(fail):
    calls=[]
    def fake_bind(lib,n,types):
        def call(*args):
            calls.append(n)
            if n=='cuDeviceGetAttribute':args[0]._obj.value={75:7,76:0,1:1024,10:32,16:80,8:49152,38:6291456,40:2,39:2048}[args[1]]
            if n=='cuCtxCreate_v2' and n not in fail:args[0]._obj.value=123
            if n in fail:raise ApiError(n+'='+str(fail[n]))
        call.__name__=n;return call
    with patch.object(dr.C,'CDLL',return_value=object()),patch.object(dr,'bind',side_effect=fake_bind):
        e=raises(lambda:dr.Device(b'fake'))
    return e.failure_receipt,calls

def nvrtc(fail):
    calls=[]
    def fake_bind(lib,n,types):
        def call(*args):
            calls.append(n)
            if n=='nvrtcVersion':args[0]._obj.value=12;args[1]._obj.value=4
            elif n=='nvrtcCreateProgram':args[0]._obj.value=1
            elif n=='nvrtcGetProgramLogSize':args[1]._obj.value=1
            if n in fail:raise ApiError(n+'='+str(fail[n]))
        return call
    with patch.object(dr.C,'CDLL',return_value=object()),patch.object(dr,'bind',side_effect=fake_bind):
        e=raises(lambda:dr.compile_kernel(b'fake'))
    return e.failure_receipt,calls

class Fake:
    def __init__(self,phase,destroyed):
        self.phase=phase;self.context_destroyed=False;self.destroyed=destroyed;self.cleanup_attempts=[];self.calls=[];self.launches=0
    def step(self,k):
        self.calls.append(k)
        if self.phase==k:raise ApiError(k+'=719')
    def function(self,*a):return V(1)
    def scratch_bound(self,*a):return 0
    def guard_scratch(self,*a):self.step('preflight')
    def reserve(self,*a):self.step('allocate');return V(1),V(2)
    def upload(self,*a):self.step('upload')
    def memset(self,*a):self.step('memset')
    def sync(self):self.step('fence')
    def stream(self):return V(3)
    def event(self):return V(4)
    def invoke(self,*a):self.step('launch');self.launches+=1
    def record(self,*a):self.step('record')
    def event_sync(self,*a):self.step('wait')
    def download(self,*a):
        self.step('download')
        return bytes(1024)+struct.pack('<III',99 if self.phase=='identity' else 17,0,1)
    def release(self,*a):self.step('release')
    def close(self):
        self.calls.append('close');self.context_destroyed=self.destroyed
        self.cleanup_attempts=[dict(api='destroy',ok=self.destroyed)]
        return [] if self.destroyed else ['cuCtxDestroy_v2=719']

def main():
    n=0
    f,c=initialization({'cuModuleLoadData':999,'cuCtxSynchronize':719,'cuCtxDestroy_v2':719})
    assert f['primary']=='cuModuleLoadData=999' and f['cleanup_errors']==['cuCtxSynchronize=719','cuCtxDestroy_v2=719']
    assert f['context_created'] and f['quarantined'] and not f['context_destroyed'] and c[-1]=='cuCtxDestroy_v2';n+=1
    f,c=initialization({'cuCtxCreate_v2':999})
    assert f['context_create_attempted'] and not f['context_created'] and f['quarantined'] and not f['context_destroyed'];n+=1
    f,c=initialization({'cuModuleLoadData':999})
    assert f['context_destroyed'] and not f['quarantined'] and not f['cleanup_errors'];n+=1
    f,c=nvrtc({'nvrtcCompileProgram':6,'nvrtcGetProgramLogSize':8,'nvrtcDestroyProgram':4})
    assert f['primary']=='nvrtcCompileProgram=6' and f['cleanup_errors']==['nvrtcGetProgramLogSize=8','nvrtcDestroyProgram=4'] and f['quarantined'];n+=1
    f,c=nvrtc({'nvrtcCompileProgram':6,'nvrtcDestroyProgram':4})
    assert f['primary']=='nvrtcCompileProgram=6' and f['cleanup_errors']==['nvrtcDestroyProgram=4'];n+=1
    p=plan(1,1);words=[[0]*256]
    for phase in ('preflight','allocate','upload','memset','fence','launch','record','wait','download','identity','release'):
        for destroyed in (False,True):
            d=Fake(phase,destroyed);e=raises(lambda:ea.session(d,p,words,'streams'))
            f=e.failure_receipt;s=f['session'];assert s['device_failure']==str(e) and not s['payloads'] and d.calls[-1]=='close'
            assert s['context_destroyed']==destroyed and f['quarantined']==(not destroyed)
            assert s['final']['initial_processed']<=p['event_limit']
            if phase in ('wait','launch','record','download','identity'):
                assert f['at_failure']['active_count']==1 and 'release' not in d.calls
                assert s['final']['mode']==('FAILED_DRAINED' if destroyed else 'QUARANTINED')
            if phase=='wait':assert 'download' not in d.calls
            n+=1
    for destroyed in (False,True):
        p2={**p,'event_limit':2};d=Fake('',destroyed)
        e=raises(lambda:ea.session(d,p2,words,'streams'));f=e.failure_receipt
        assert f['primary']=='adapter event cap' and f['epilogue']['abort_reason']=='EVENT_CAP'
        assert f['session']['final']['initial_processed']==2 and f['session']['final']['recovery_processed']==int(destroyed)
        assert f['session']['final']['mode']==('FAILED_DRAINED' if destroyed else 'QUARANTINED')
        assert len(f['recovery_events'])==int(destroyed);n+=1
    cli=cli_module();err=ApiError('cuModuleLoadData=999')
    dr.failure_receipt(err,'module_load',['cuCtxDestroy_v2=719'],context_created=True,context_handle_observed=True,context_destroyed=False,quarantined=True)
    with patch.object(cli,'compile_kernel',return_value=b'fake'),patch.object(cli,'Device',side_effect=err):
        lazy=cli.LazyDevice();assert raises(lazy) is err
        log=io.StringIO()
        with contextlib.redirect_stderr(log):assert lazy.close()==['cuCtxDestroy_v2=719']
        j=json.loads(log.getvalue());assert j['device_initialized'] and j['quarantined'] and j['initialization_failure']['primary']==str(err);n+=1
    # Explicit public CLI failure + cleanup must preserve the entire failure projection.
    result=dict(device_failure='cuEventSynchronize=719',cleanup_errors=['cuCtxDestroy_v2=719'],trace=[{'event':{'kind':'FAIL'}}],final={'mode':'QUARANTINED'},payloads=[])
    fake_stdin=type('In',(),{'buffer':io.BytesIO(b'{}')})()
    stdout=io.StringIO();stderr=io.StringIO()
    with patch.object(cli,'b03',return_value=result),patch.object(cli.LazyDevice,'close',return_value=['cuCtxDestroy_v2=719']),patch.object(sys,'argv',['candidate.py','B03']),patch.object(sys,'stdin',fake_stdin),contextlib.redirect_stdout(stdout),contextlib.redirect_stderr(stderr):
        assert cli.main()==1
    j=json.loads(stderr.getvalue());assert not stdout.getvalue() and j['failure_receipt']['session']==result and j['failure_receipt']['primary']==result['device_failure'];n+=1
    cleanup_test()
    print('P1_DEVELOPER_FAULT_PASS',n+2,flush=True)
if __name__=='__main__':main()
