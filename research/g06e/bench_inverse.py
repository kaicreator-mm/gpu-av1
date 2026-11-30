"""Matched single-invocation native vs GPU wall, shared packed input and full projection."""
import ctypes as C,os,sys,time,json,statistics
from pathlib import Path
import inverse_cli as m
from test_inverse import block
from driver import U,F
def med(f):
    f();vals=[]
    for _ in range(3):
        t=time.perf_counter_ns();f();vals.append((time.perf_counter_ns()-t)/1e6)
    return dict(median=statistics.median(vals),samples=vals)
def main():
    lib=C.CDLL(str(Path(__file__).with_name('libinverse.so')));fn=lib.inverse_native
    fn.argtypes=[C.c_void_p,C.c_void_p,C.c_uint,C.c_int];fn.restype=C.c_int
    with m.Device(m.compile_kernel(Path(__file__).with_name('inverse.cu').read_bytes())) as d:
        for n in m.SIZES:
            for count in (1,8,32,128):
                a=[block(n,128,i,i%min(n,32)**2) for i in range(count)]
                raw=m.packed(a);p=C.create_string_buffer(raw);out=C.create_string_buffer(m.OUT*4*count)
                assert fn(p,out,count,1)==0
                expected=m.project(a,out.raw)
                # Ignore unused padding and rejected fields, compare complete logical projection.
                cpu={};cpu_raw={}
                for t in (1,2,4,8,16):
                    def compute():
                        if fn(p,out,count,t):raise RuntimeError('native error')
                    cpu_raw[str(t)]=med(compute)
                    def full():
                        rr=m.packed(a);pp=C.create_string_buffer(rr);oo=C.create_string_buffer(m.OUT*4*count)
                        assert fn(pp,oo,count,t)==0
                        res=m.project(a,oo.raw);assert res==expected
                    cpu[str(t)]=med(full)
                x,y=d.reserve([len(raw),m.OUT*4*count]);d.upload(x,raw)
                f=d.function('inverse_blocks');e0,e1=d.event(),d.event()
                def launch():
                    d.record(e0,None);d.invoke(f,count,64,[x,y,U(count)]);d.record(e1,None);d.event_sync(e1)
                    z=F();d.elapsed(C.byref(z),e0,e1);return float(z.value)
                launch();events=[launch() for _ in range(3)]
                assert m.project(a,d.download(y,m.OUT*4*count))==expected
                def full_gpu():
                    rr=m.packed(a);d.upload(x,rr);launch();res=m.project(a,d.download(y,m.OUT*4*count));assert res==expected
                gpu=med(full_gpu)
                for z in (y,x):d.release(z)
                for e in (e0,e1):d.event_destroy(e);d.events=[v for v in d.events if v is not e]
                print(json.dumps(dict(size=n,blocks=count,cpu_raw=cpu_raw,cpu_full=cpu,gpu_resident_events=events,gpu_full=gpu,device_peak=d.peak,scratch=d.scratch_peak_bound)),flush=True)
    print('E01_MATCHED_SINGLE_LAUNCH_PASS',flush=True)
if __name__=='__main__':main()
