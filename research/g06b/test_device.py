"""Developer device-level checks. Not full JSON or scheduler integration."""
import random,struct,json,hashlib
from pathlib import Path
from driver import Device,compile_kernel,U
rng=random.Random(6017)
def pack(fmt,x):return struct.pack('<'+str(len(x))+fmt,*x)
def unpack(fmt,b):return list(struct.unpack('<'+str(len(b)//struct.calcsize(fmt))+fmt,b))
def metric_test(dev,batch):
    data=bytearray();desc=[];expected=[]
    dims=[(1,1),(2,2),(4,4),(8,8),(16,16),(32,32),(64,64),(7,13)]
    for i in range(batch):
        w,h=dims[i%len(dims)];n=w*h;a=bytes(rng.randrange(256) for _ in range(n));off=len(data);data.extend(a)
        for j in range(16):
            b=bytes([255])*n if j==0 else a if j==1 else rng.randbytes(n)
            c=len(data);data.extend(b);mode=j%2;desc.extend([off,c,n,mode])
            expected.append(sum((x-y)**2 if mode else abs(x-y) for x,y in zip(a,b)))
    # Maximum-contrast controls for both metrics.
    for mode in (0,1):
        off=len(data);data.extend(bytes(4096));c=len(data);data.extend(bytes([255])*4096)
        desc.extend([off,c,4096,mode]);expected.append(4096*(65025 if mode else 255))
    for name,block in [('metric_serial',128),('metric_cta',128)]:
        grid=len(expected) if name=='metric_cta' else (len(expected)+127)//128
        out,t=dev.compute(name,[bytes(data),pack('I',desc)],8*len(expected),len(expected),block,grid)
        assert unpack('Q',out)==expected,(name,batch)
        print(json.dumps(dict(lane='B01',variant=name,batch=batch,exact_costs=len(expected),**t)),flush=True)
    return 2*len(expected)

def ref_trial(base,steps,overlay,limit,ordinal):
    state=base[:];dirty=set();conversions=0;full=not overlay;cost=0;executed=0;status=0
    for i,j,delta,mode,sym,target in steps:
        executed+=1;r=state[j]+delta
        if not 0<=r<=255:status=1;break
        if state[13]==65535:status=2;break
        c=state[12];p=state[8+sym]
        cost+=(r-target)**2+1+abs(mode-state[4+i])+p+c%4
        updates={i:r,4+i:mode,8+sym:min(32,p+1),12:(3*c+sym+mode)%65536,13:state[13]+1}
        if not full:
            dirty|={k for k,v in updates.items() if state[k]!=v}
            if len(dirty)>limit:conversions+=1;full=True
        for k,v in updates.items():state[k]=v
    return [status,executed,0 if status else cost,conversions,ordinal]+([0]*14 if status else state)

def trial_test(dev,batch):
    cases=[]
    for i in range(batch*8):
        base=[rng.randrange(256) for _ in range(4)]+[rng.randrange(16) for _ in range(4)]+[rng.randrange(33) for _ in range(4)]+[rng.randrange(65536),65535 if i%17==0 else rng.randrange(65528)]
        steps=[(rng.randrange(4),rng.randrange(4),rng.randrange(-100,101),rng.randrange(16),rng.randrange(4),rng.randrange(256)) for _ in range(1+i%8)]
        cases.append((base,steps))
    total=0
    for overlay,limit in [(0,14),(1,0),(1,1),(1,4),(1,14)]:
        inp=[];exp=[]
        for i,(base,steps) in enumerate(cases):
            inp+=base+[len(steps),overlay,limit]+[v for s in steps for v in s]+[0]*(48-6*len(steps))
            exp+=ref_trial(base,steps,overlay,limit,i)
        out,t=dev.compute('trial',[pack('i',inp)],19*4*len(cases),len(cases),128,(len(cases)+127)//128)
        actual=unpack('I',out)
        if actual!=exp:
            k=next(i for i,(a,b) in enumerate(zip(actual,exp)) if a!=b);raise AssertionError((batch,overlay,limit,k,actual[k],exp[k]))
        total+=len(cases)
        print(json.dumps(dict(lane='B02',batch=batch,overlay=overlay,limit=limit,exact_trials=len(cases),**t)),flush=True)
    return total

def payload_test(dev):
    total=0
    for width in (1,2,4,8):
        jobs=[]
        for frame in range(width):
            x=[rng.getrandbits(32) for _ in range(256)];p,o=dev.reserve([1024,1036]);dev.upload(p,pack('I',x));dev.memset(o,255,1036);dev.sync()
            s=dev.stream();e=dev.event();g=17;epoch=frame+1
            dev.invoke(dev.function('payload'),1,256,[p,o,U(g),U(frame),U(epoch)],s);dev.record(e,s)
            jobs.append((p,o,s,e,[(v^((g<<16)|epoch))+frame+i & 0xffffffff for i,v in enumerate(x)]+[g,frame,epoch]))
        for p,o,s,e,expected in reversed(jobs):
            dev.event_sync(e);raw=dev.download(o,1036);assert unpack('I',raw)==expected
            print(json.dumps(dict(lane='B03-device',width=width,frame=expected[-2],words=256,sha256=hashlib.sha256(raw[:1024]).hexdigest(),actual_event_complete=True)),flush=True)
            dev.release(o);dev.release(p);total+=1
    return total

def main():
    cubin=compile_kernel(Path(__file__).with_name('kernels.cu').read_bytes())
    with Device(cubin) as dev:
        a=sum(metric_test(dev,n) for n in (1,8,32,128))
        b=sum(trial_test(dev,n) for n in (1,32,128,1024))
        c=payload_test(dev)
        print(json.dumps(dict(metric_values=a,trial_records=b,tagged_payloads=c,launches=dev.launches,peak_device_bytes=dev.peak,pinned_bytes=0)),flush=True)
    print('DEVICE_CORE_DEVELOPER_PASS',flush=True)
if __name__=='__main__':main()
