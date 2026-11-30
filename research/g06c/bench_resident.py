"""Matched direct gather/packed GPU benchmark with four batches per immutable frame set."""
import ctypes as C,base64,json,random,time,statistics,hashlib,sys
from pathlib import Path
from resident import Device,compile_kernel,Resident,validate,descriptors,pack,unpack,U,F,sha
from driver import V,Z,I
from test_resident import plane
rng=random.Random(618)
def stats(v):return dict(median=statistics.median(v),min=min(v),max=max(v),samples=v)
def measure(f):
    f();v=[]
    for _ in range(3):
        t=time.perf_counter_ns();f();v.append((time.perf_counter_ns()-t)/1e6)
    return stats(v)
def main():
    root=Path(__file__).parent;lib=C.CDLL(str(root/'libgather.so'))
    direct=lib.direct_gather;direct.argtypes=[V,Z,V,V,U,I];direct.restype=I
    prep=lib.pack_gather;prep.argtypes=[V,Z,V,U,V,Z,V];prep.restype=I
    source=plane(1920,1080,1952);refs=[plane(1920,1080,1984),plane(1919,1079,1920)]
    # Combined compilation is benchmark-only. Candidate compiles gather.cu alone.
    binary=compile_kernel((root/'gather.cu').read_bytes()+b'\n'+(root.parent/'g06b/kernels.cu').read_bytes())
    with Device(binary) as d:
        for nr in (8,32,128):
            for size in (8,16,32,64):
                batches=[];validation=[]
                for repeat in range(4):
                    reqs=[]
                    for i in range(nr):
                        # Most interior, every eighth request and candidate at an edge.
                        x=rng.randrange(0,1920-size);y=rng.randrange(0,1080-size)
                        if i%8==0:x=-size//2
                        keys=set()
                        for _ in range(4096):
                            if len(keys)==128:break
                            ref=rng.randrange(2);w,h=refs[ref]['width'],refs[ref]['height']
                            rx=rng.randrange(0,w-size);ry=rng.randrange(0,h-size)
                            if len(keys)%8==0:rx=-size//2
                            keys.add((ref,ry,rx))
                        assert len(keys)==128
                        reqs.append(dict(x=x,y=y,width=size,height=size,metric='SSD' if i%2 else 'SAD',candidates=[list(k) for k in sorted(keys)],K=8,attempt_limit=128))
                    q=dict(source=source,references=refs,requests=reqs)
                    t=time.perf_counter_ns();v=validate(q);desc,mp=descriptors(v,'order');validation.append((time.perf_counter_ns()-t)/1e6)
                    assert len(mp)==nr*128;batches.append((v,desc,mp))
                n=nr*128;v=batches[0][0];p0=C.create_string_buffer(v['data']);output=C.create_string_buffer(n*8)
                db=[C.create_string_buffer(pack('i',x[1])) for x in batches]
                expected=[]
                def host(k,threads):
                    rc=direct(p0,len(v['data']),db[k],output,n,threads)
                    if rc:raise RuntimeError('native gather error '+str(rc))
                    return output.raw
                for k in range(4):expected.append(host(k,1))
                cpu={}
                for threads in (1,2,4,8,16):
                    def wave():
                        for k in range(4):
                            if host(k,threads)!=expected[k]:raise RuntimeError('CPU disagreement')
                    cpu[str(threads)]=measure(wave)
                resident=Resident(d,v)
                res=[];full_rank=[]
                for k,(vv,desc,mp) in enumerate(batches):
                    assert vv['plane_ids']==v['plane_ids'] and vv['data']==v['data']
                    def one():
                        costs,diag=resident.run(desc,repeat=0)
                        assert pack('Q',costs)==expected[k]
                        return diag
                    one();samples=[one() for _ in range(3)]
                    res.append(dict(kernel_ms=stats([x['kernel_ms'][0] for x in samples]),
                        single_batch_wall_ms=stats([x['wall_ms'] for x in samples]),
                        descriptor_bytes=samples[0]['descriptor_bytes'],output_bytes=samples[0]['output_bytes']))
                    # Full semantics uses independent uncharged comparator and exact host ranking.
                    from resident import evaluate
                    ec=unpack('Q',expected[k])
                    expvec=[[] for _ in vv['requests']]
                    for (i,key),cost in zip(mp,ec):expvec[i].append(dict(key=list(key),cost=cost))
                    def full():
                        result,_=evaluate(vv,resident.run)
                        for i,rr in enumerate(result['results']):
                            assert rr['admitted_vector']==rr['universe_vector']==expvec[i]
                            ranked=sorted(expvec[i],key=lambda x:(x['cost'],x['key']))[:8]
                            assert rr['ranking']==[dict(x,metric=vv['requests'][i]['metric']) for x in ranked]
                    full_rank.append(measure(full))
                setup=resident.setup_ms;assert resident.upload_count==1;resident.close()
                cap=nr*129*size*size;packed=C.create_string_buffer(cap);pd=C.create_string_buffer(n*16)
                packing=[];packed_events=[];packed_wall=[]
                for k in range(4):
                    def prepare():
                        if prep(p0,len(v['data']),db[k],n,packed,cap,pd):raise RuntimeError('pack rejected')
                    packing.append(measure(prepare))
                    raw=packed.raw;des=pd.raw
                    a,b,c=d.reserve([len(raw),len(des),n*8]);d.upload(a,raw);d.upload(b,des);d.memset(c,255,n*8)
                    fn=d.function('metric_cta');e0,e1=d.event(),d.event()
                    def kernel():
                        d.record(e0,None);d.invoke(fn,n,128,[a,b,c,U(n)]);d.record(e1,None);d.event_sync(e1)
                        t=F();d.elapsed(C.byref(t),e0,e1);return float(t.value)
                    kernel();samples=[kernel() for _ in range(3)]
                    assert d.download(c,n*8)==expected[k]
                    def transfer():
                        d.upload(a,raw);d.upload(b,des);kernel()
                        if d.download(c,n*8)!=expected[k]:raise RuntimeError('packed disagreement')
                    packed_events.append(stats(samples));packed_wall.append(measure(transfer))
                    for x in (c,b,a):d.release(x)
                    for e in (e0,e1):d.event_destroy(e);d.events=[x for x in d.events if x is not e]
                print(json.dumps(dict(requests=nr,block=size,candidates=n,batches=4,planes_bytes=len(v['data']),resident_initial_setup_ms=setup,
                    validation_ms=validation,cpu_four_batch_ms=cpu,resident=res,full_semantic_ms=full_rank,packed_bytes_per_batch=cap+n*16,
                    packed_prep_ms=packing,packed_event_ms=packed_events,packed_transfer_wall_ms=packed_wall,
                    exact_hashes=[sha(x) for x in expected])),flush=True)
        print(json.dumps(dict(launches=d.launches,explicit_peak=d.peak,scratch_peak=d.scratch_peak_bound)),flush=True)
    print('C01_MATCHED_BENCH_PASS',flush=True)
if __name__=='__main__':main()
