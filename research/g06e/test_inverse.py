"""Developer differential, exhaustive impulse positions, DC formula and native timing."""
import ctypes as C,random,json,sys,statistics,time
from pathlib import Path
import inverse_cli as m
import inverse_scalar as s
import dc_wire
rng=random.Random(171)
def block(n,q,k,i=0,coeff=None):
    a=[0]*min(n,32)**2 if coeff is None else coeff
    if coeff is None:a[i]=(-1 if k%2 else 1)*(1+k%9)
    return dict(size=n,qindex=q,ordinal=k,coeff=a,prediction=[(j*11+k*13)%256 for j in range(n*n)])
def chunks(a):return [a[i:i+128] for i in range(0,len(a),128)]
def main():
    lib=C.CDLL(str(Path(__file__).with_name('libinverse.so')));fn=lib.inverse_native
    fn.argtypes=[C.c_void_p,C.c_void_p,C.c_uint,C.c_int];fn.restype=C.c_int
    def native(a,threads=1):
        raw=m.packed(a);p=C.create_string_buffer(raw);out=C.create_string_buffer(m.OUT*4*len(a))
        assert fn(p,out,len(a),threads)==0
        return m.project(a,out.raw)
    basic=[]
    for n in m.SIZES:
        for q in (1,20,21,60,61,120,121,128,255):
            for j in (0,1,min(n,32)**2-1):
                basic.append(block(n,q,len(basic),j))
        for k in range(4):
            z=[rng.randint(-1023,1023) if k%2 else rng.randint(-5,5) for _ in range(min(n,32)**2)]
            basic.append(block(n,255 if k%2 else 128,len(basic),coeff=z))
    with m.Device(m.compile_kernel(Path(__file__).with_name('inverse.cu').read_bytes())) as d:
        good=bad=0
        for a in chunks(basic):
            exp=[s.inverse(x) for x in a];assert native(a)==exp
            got,_=m.run_device(d,a)
            for x,y in zip(got,exp):assert x==y,(x['ordinal'],x['status'],y['status'])
            good+=sum(x['status']=='OK' for x in got);bad+=sum(x['status']!='OK' for x in got)
        print(json.dumps(dict(scalar_exact=len(basic),accepted=good,arithmetic_rejected=bad)),flush=True)
        if '--small' not in sys.argv:
            total=0
            for n in m.SIZES:
                for a in chunks([block(n,128,k,k) for k in range(min(n,32)**2)]):
                    got,_=m.run_device(d,a);assert native(a)==got;total+=len(a)
            print('IMPULSE_NATIVE_GPU_EXACT',total,flush=True)
            for n in (32,64):
                for a in chunks([block(n,128,q+1023,coeff=[q]+[0]*1023) for q in range(-1023,1024)]):
                    got,_=m.run_device(d,a);assert native(a)==got
                    for x,b in zip(got,a):
                        r=dc_wire.dc(b['coeff'][0],n);assert x['status']=='OK' and all(v==r for v in x['residual'])
                print('DC_FULL_GPU_EXACT',n,2047,flush=True)
            for n in m.SIZES:
                for count in (1,8,32,128):
                    a=[block(n,128,i,i%min(n,32)**2) for i in range(count)];exp=native(a);times={}
                    for threads in (1,2,4,8,16):
                        native(a,threads);v=[]
                        for _ in range(3):
                            t=time.perf_counter_ns();res=native(a,threads);v.append((time.perf_counter_ns()-t)/1e6);assert res==exp
                        times[str(threads)]=statistics.median(v)
                    got,diag=m.run_device(d,a,3);assert got==exp
                    print(json.dumps(dict(n=n,count=count,cpu_wall_including_pack_projection_ms=times,gpu=diag)),flush=True)
        print(json.dumps(dict(launches=d.launches,peak=d.peak,scratch=d.scratch_peak_bound)),flush=True)
    print('E01_DEV_PASS',flush=True)
if __name__=='__main__':main()
