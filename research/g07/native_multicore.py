"""Native multicore baseline; exact accepted comparator and kernel, no codec claim."""
import ctypes as C,random,struct,time,statistics,json,hashlib,sys
from pathlib import Path
from driver import Device,compile_kernel,U,V,F,Z,I
root=Path.cwd();lib=C.CDLL(sys.argv[1])
cpu=lib.parallel_metric;cpu.argtypes=[V,Z,V,V,U,I];cpu.restype=I
def stats(v):return dict(median=statistics.median(v),min=min(v),max=max(v),samples=v)
def measure(f):
    f();v=[]
    for _ in range(5):
        t=time.perf_counter_ns();f();v.append((time.perf_counter_ns()-t)/1e6)
    return stats(v)
rng=random.Random(708)
with Device(compile_kernel((root/'kernels.cu').read_bytes())) as d:
    for requests in (8,32,128):
        for size in (256,1024,4096):
            data=bytearray();desc=[]
            for i in range(requests):
                a=len(data);data+=rng.randbytes(size)
                for j in range(128):
                    b=len(data);data+=rng.randbytes(size);desc.extend([a,b,size,j%2])
            n=len(desc)//4;raw=bytes(data);db=struct.pack('<%dI'%len(desc),*desc);outsz=n*8
            p0=C.create_string_buffer(raw);p1=C.create_string_buffer(db);out=C.create_string_buffer(outsz)
            def host(threads):
                rc=cpu(p0,len(raw),p1,out,n,threads)
                if rc:raise RuntimeError('CPU count/affinity/metric error '+str(rc))
            host(1);expected=out.raw;rows={}
            for threads in (1,2,4,8,16):
                rows[str(threads)]=measure(lambda:host(threads));assert out.raw==expected
            a,b,c=d.reserve([len(raw),len(db),outsz]);d.upload(a,raw);d.upload(b,db);d.memset(c,255,outsz)
            f=d.function('metric_cta');e0,e1=d.event(),d.event()
            def gpu():
                d.record(e0,None);d.invoke(f,n,128,[a,b,c,U(n)]);d.record(e1,None);d.event_sync(e1)
                t=F();d.elapsed(C.byref(t),e0,e1);return float(t.value)
            gpu();events=[gpu() for _ in range(5)];assert d.download(c,outsz)==expected
            def transferred():
                d.upload(a,raw);d.upload(b,db);gpu()
                assert d.download(c,outsz)==expected
            full=measure(transferred)
            for x in (c,b,a):d.release(x)
            for e in (e0,e1):d.event_destroy(e);d.events=[x for x in d.events if x is not e]
            print(json.dumps(dict(requests=requests,samples=size,candidates=n,bytes_in=len(raw)+len(db),bytes_out=outsz,
                 avx2_threads_ms=rows,gpu_event_ms=stats(events),gpu_transfer_wall_ms=full,exact_sha256=hashlib.sha256(expected).hexdigest())),flush=True)
    print(json.dumps(dict(peak=d.peak,scratch_bound=d.scratch_peak_bound,launches=d.launches)),flush=True)
print('NATIVE_MULTICORE_MATCHED_PASS',flush=True)

