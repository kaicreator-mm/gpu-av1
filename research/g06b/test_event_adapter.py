"""Developer B03 integration tests, not fresh independent Oracle."""
import json,random,hashlib,struct
from pathlib import Path
from driver import Device,compile_kernel,I,C,ApiError
from event_adapter import session
from scheduler import x07
rng=random.Random(703)

def plan(n,width,chain=False):
    return dict(generation=17,plans=[dict(generation=17,reads=[0] if chain and i else [],refresh_mask=1 if chain else 0,extra_deps=[]) for i in range(n)],events=[],frame_pool=n,max_reader_leases=32,max_output_leases=n,max_active_work=width,max_completed_pending=n,event_limit=128,tick_limit=2,drain_tick_limit=2)

def check(dev,p,mode,fault='none',delivery='ascending'):
    words=[[rng.getrandbits(32) for _ in range(256)] for _ in p['plans']]
    r=session(dev,p,words,mode,fault,delivery)
    tape=[e['event'] for e in r['trace']]
    replay=x07({**p,'events':tape})
    assert replay['final']==r['final']
    assert [e['snapshot'] for e in replay['events']]==[e['snapshot'] for e in r['trace']]
    if fault in ('cancel','suppressed'):
        assert r['final']['mode']=='FAILED_DRAINED' and r['final']['ordered_output']==[] and not r['payloads']
        assert any(e['event']['kind']=='DRAIN' for e in r['trace'])
        if fault=='suppressed':assert any(e['snapshot']['mode']=='QUARANTINED' for e in r['trace'])
    else:
        assert r['final']['mode']=='SUCCESS' and r['final']['ordered_output']==list(range(len(words)))
        for row in r['payloads']:
            i=row['frame'];expected=[((x^((p['generation']<<16)|(i+1)))+i+j)&0xffffffff for j,x in enumerate(words[i])]
            assert row['words']==expected and row['sha256']==hashlib.sha256(struct.pack('<256I',*expected)).hexdigest()
        assert len(r['payloads'])==len(words)
        if fault=='stale':assert sum(e['status']=='STALE_ID' for e in r['trace'])==1
    print(json.dumps(dict(mode=mode,fault=fault,delivery=delivery,frames=len(words),width=p['max_active_work'],chain=bool(p['plans'][-1]['reads']),events=len(tape),actual_payloads=len(r['payloads']),graph_launches=r['graph_launches'],terminal=r['final']['mode'],trace_sha256=hashlib.sha256(json.dumps(r,sort_keys=True,separators=(',',':')).encode()).hexdigest())),flush=True)

def main():
    cubin=compile_kernel(Path(__file__).with_name('kernels.cu').read_bytes())
    with Device(cubin) as dev:
        n=0
        for mode in ('serial','streams','graph'):
            for width in (1,2,4,8):check(dev,plan(width,width),mode);n+=1
            check(dev,plan(4,4,True),mode);n+=1
            for fault in ('stale','cancel','suppressed'):check(dev,plan(4,4),mode,fault);n+=1
        check(dev,plan(4,4),'streams',delivery='reverse');n+=1
        # Safe invalid device ordinal; no corrupting kernel, no reset.
        try:dev.getdev(C.byref(I()),-1)
        except ApiError as e:print('EXPECTED_BENIGN_API_FAILURE',str(e))
        else:raise AssertionError('invalid device ordinal accepted')
        print(json.dumps(dict(sessions=n,device_node_executions=dev.launches,peak_device_bytes=dev.peak)),flush=True)
    for mode in ('serial','streams','graph'):
        with Device(cubin) as dev:
            p=plan(4,4)
            words=[[rng.getrandbits(32) for _ in range(256)] for _ in p['plans']]
            result=session(dev,p,words,mode,'api_error')
            assert result['device_failure']=='cuDeviceGet=101' and result['context_destroyed']
            assert result['final']['mode']=='FAILED_DRAINED' and result['final']['ordered_output']==[]
            assert result['trace'][-1]['event']['kind']=='SESSION_DESTROYED'
            assert not result['cleanup_errors']
            print(json.dumps(dict(mode=mode,real_api_failure=result['device_failure'],context_destroyed=result['context_destroyed'],terminal=result['final']['mode'])),flush=True)
    print('B03_DEVELOPER_PASS')
if __name__=='__main__':main()
