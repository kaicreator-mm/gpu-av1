"""G07 matched workload multi-core diagnostic; uses exact accepted G06-B kernel and comparator."""
import ctypes as C,os,random,struct,time,statistics,json,hashlib,threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from driver import Device,compile_kernel,U,V,F,Z,I
def stats(v):return dict(median=statistics.median(v),min=min(v),max=max(v),samples=v)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def measure(f):
    f();v=[]
    for _ in range(5):
        t=time.perf_counter_ns();f();v.append((time.perf_counter_ns()-t)/1e6)
    return stats(v)
root=Path.cwd();assert sha(root/'kernels.cu')=='a1e89735f7c68b7208717931a30b64089e1b91663d3bfe0cdc9006bb41d9b37d'
assert sha(root/'libcpu_metric.so')=='757f4e3ff777df59d1a61c84477217f19358fb6228ac5d7a7180dc0f555aa259'
lib=C.CDLL(str(root/'libcpu_metric.so'));cpu=lib.cpu_metric;cpu.argtypes=[V,Z,V,V,U,I];cpu.restype=I
lib.metric_avx2_supported.restype=I;assert lib.metric_avx2_supported()==1
cpus=sorted(os.sched_getaffinity(0));assert len(cpus)>=16 and set(range(16))<=set(cpus)
print(json.dumps(dict(affinity=cpus,physical_order=list(range(8)),smt_order=list(range(8,16)),cpu_library_sha256=sha(root/'libcpu_metric.so'))),flush=True)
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
            def part(start,end):
                if cpu(p0,len(raw),C.byref(p1,start*16),C.byref(out,start*8),end-start,1):raise RuntimeError('CPU rejected')
            part(0,n);expected=out.raw
            rows={}
            for threads in (1,2,4,8,16):
                # Warm persistent pool, fixed physical-first affinity, barrier starts each timed wave.
                lock=threading.Lock();ids=iter(cpus[:threads]);barrier=threading.Barrier(threads)
                def init():
                    with lock:idx=next(ids)
                    os.sched_setaffinity(0,{idx})
                def task(k):
                    barrier.wait(timeout=5);part(k*n//threads,(k+1)*n//threads)
                with ThreadPoolExecutor(max_workers=threads,initializer=init) as pool:
                    def work():
                        fs=[pool.submit(task,k) for k in range(threads)]
                        for f in fs:f.result(timeout=10)
                    rows[str(threads)]=measure(work);assert out.raw==expected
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
print('MULTICORE_MATCHED_DIAGNOSTIC_PASS',flush=True)

