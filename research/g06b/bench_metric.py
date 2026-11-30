"""Matched packed metric workload, actual CPU and GPU results before timing."""
import ctypes as C,random,struct,time,statistics,json,hashlib
from pathlib import Path
from driver import Device,compile_kernel,U,V,F,I,Z,P,D
from test_device import pack,unpack
def stats(v):return dict(min=min(v),median=statistics.median(v),max=max(v),samples=v)
def main():
    root=Path(__file__).parent
    rng=random.Random(708)
    lib=C.CDLL(str(root/'libcpu_metric.so'))
    cpu=lib.cpu_metric;cpu.argtypes=[V,Z,V,V,U,I];cpu.restype=I
    lib.metric_avx2_supported.argtypes=[];lib.metric_avx2_supported.restype=I
    assert lib.metric_avx2_supported()==1
    cubin=compile_kernel((root/'kernels.cu').read_bytes())
    with Device(cubin) as dev:
        for nreq in (1,8,32,128):
            for size in (64,256,1024,4096):
                # 128 candidates per request, shared source per request; max 67.7 MiB.
                data=bytearray();desc=[]
                for i in range(nreq):
                    a=len(data);data+=rng.randbytes(size)
                    for j in range(128):
                        b=len(data);data+=rng.randbytes(size);desc.extend([a,b,size,j%2])
                n=len(desc)//4;raw=bytes(data);db=pack('I',desc);outsz=8*n
                p0=C.create_string_buffer(raw);p1=C.create_string_buffer(db);out=C.create_string_buffer(outsz)
                def host(simd):
                    rc=cpu(p0,len(raw),p1,out,n,simd)
                    if rc:raise RuntimeError('CPU comparator rejected')
                    return out.raw
                expected=host(0);assert host(1)==expected
                def measure(f,repeat=3):
                    f();v=[]
                    for _ in range(repeat):
                        t=time.perf_counter_ns();f();v.append((time.perf_counter_ns()-t)/1e6)
                    return stats(v)
                h0=measure(lambda:host(0));h1=measure(lambda:host(1))
                for name in ('metric_serial','metric_cta'):
                    # Resident timing: same actual packed bytes, output checked independently.
                    a,b,c=dev.reserve([len(raw),len(db),outsz]);dev.upload(a,raw);dev.upload(b,db);dev.memset(c,255,outsz)
                    f=dev.function(name);grid=n if name=='metric_cta' else (n+127)//128
                    e0,e1=dev.event(),dev.event()
                    def run():
                        dev.record(e0,None);dev.invoke(f,grid,128,[a,b,c,U(n)]);dev.record(e1,None);dev.event_sync(e1)
                        t=F();dev.elapsed(C.byref(t),e0,e1);return float(t.value)
                    run();events=[run() for _ in range(3)]
                    assert dev.download(c,outsz)==expected
                    def transferred():
                        dev.upload(a,raw);dev.upload(b,db);run()
                        if dev.download(c,outsz)!=expected:raise RuntimeError('transfer result mismatch')
                    full=measure(transferred)
                    for x in (c,b,a):dev.release(x)
                    for e in (e0,e1):dev.event_destroy(e);dev.events=[x for x in dev.events if x is not e]
                    print(json.dumps(dict(requests=nreq,samples_per_candidate=size,candidates=n,variant=name,packed_bytes=len(raw)+len(db),output_bytes=outsz,scalar_ms=h0,avx2_ms=h1,gpu_event_ms=stats(events),gpu_transfer_wall_ms=full,result_sha256=hashlib.sha256(expected).hexdigest())),flush=True)
        print(json.dumps(dict(explicit_peak_device_bytes=dev.peak,launches=dev.launches,pinned_bytes=0)),flush=True)
    print('MATCHED_METRIC_BENCH_PASS')
if __name__=='__main__':main()
