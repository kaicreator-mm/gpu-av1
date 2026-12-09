"""Actual V100 resident source/reference candidate preparation witness.
Uses the existing native CPU algorithm and NVRTC/Driver harness.
Not the integrated encoder or generic planner; no production timing claim.
"""
import array,bisect,ctypes as C,hashlib,importlib.util,json,pathlib,re,struct,sys,time
root=pathlib.Path(__file__).resolve().parents[4]
outdir=pathlib.Path(sys.argv[1]);outdir.mkdir(parents=True,exist_ok=True)
media=pathlib.Path(sys.argv[2]);libpath=pathlib.Path(sys.argv[3])
spec=importlib.util.spec_from_file_location("driver",root/"research/hw_r5/tasks/S05/device-chain/nvrtc_driver.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
sha=lambda b:hashlib.sha256(b).hexdigest()
assert sha(libpath.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe"
asset=(root/"native/src/key_assets.inc").read_text()
def ints(name):
    a=re.search(r"\b"+name+r"\[\]\s*=\s*\{([^}]+)\}",asset)
    assert a,name
    return list(map(int,re.findall(r"-?\d+",a.group(1))))
tables=[];bases=[];norms=[];cpu_tables={}
I=C.c_int;L=C.c_int64;B=C.c_ubyte;U=C.c_uint
for n in (16,32,64):
    levels=ints("levels"+str(n));basis=ints("basis"+str(n));norm=ints("norm"+str(n))
    assert len(levels)==2047 and len(basis)==15*n*n and len(norm)==15
    best={}
    for q,r in enumerate(levels,-1023):
        if r not in best or (abs(q),q)<(abs(best[r]),best[r]):best[r]=q
    pairs=sorted(best.items())
    table=[len(pairs)]+[v for pair in pairs for v in pair]
    tables.extend(table+[0]*(4095-len(table)));bases.extend(basis);norms.extend(norm)
    cpu_tables[n]=(pairs,[p[0] for p in pairs],(I*len(basis))(*basis),(L*15)(*norm))
def pad(frame,w,h):
    out=bytearray();pos=0;planes=[]
    for p in range(3):
        stride=w//(2 if p else 1);rows=h//(2 if p else 1);padded=((h+63)//64*64)//(2 if p else 1)
        a=frame[pos:pos+stride*rows];assert len(a)==stride*rows
        planes.append((len(out),stride,padded))
        out.extend(a);out.extend(a[-stride:]*(padded-rows));pos+=stride*rows
    assert pos==len(frame)
    return bytes(out),planes
source=bytearray();reference=bytearray();segments=[];manifest=[]
for tag,w,h,expected in (("real-small",640,384,"d7933de4c2b238eda6ec51f0a6fbc86598a29c5997a46b2d206d13db72f8fd4f"),("real-hd",1920,1080,"50e9be7636f2f59050185734edd8f7d1eeee9d0c7810e5a6e70fada2826b962d")):
    raw=(media/(tag+"-source.yuv")).read_bytes();rec=(media/(tag+"-session.yuv")).read_bytes();length=w*h*3//2
    assert sha(raw)==expected and len(raw)==len(rec)==2*length
    s,planes=pad(raw[length:],w,h);r,rplanes=pad(rec[:length],w,h);assert planes==rplanes
    base=len(source);source.extend(s);reference.extend(r);regions=[]
    def add(p,x,y,n):
        start,stride,rows=planes[p];assert x+n<=stride and y+n<=rows
        regions.append((base+start+y*stride+x,stride,n,len(regions)))
    def leaf(x,y,n):
        for p in range(3):add(p,x*(16 if p else 32),y*(16 if p else 32),n//2 if p else n)
        for j in range(2):
            for i in range(2):add(0,x*32+i*n//2,y*32+j*n//2,n//2)
    for by in range((h+63)//64):
        for bx in range(w//64):
            leaf(2*bx,2*by,64)
            if (by+1)*64<=h:
                for j in range(2):
                    for i in range(2):leaf(2*bx+i,2*by+j,32)
    segments.append(regions)
    manifest.append(dict(tag=tag,geometry=[w,h],regions=len(regions),source_sha256=sha(raw),reference_sha256=sha(rec[:length]),resident_plane_bytes=len(s)))
lib=C.CDLL(str(libpath));anchor=lib.inter_anchor
anchor.argtypes=[I,C.POINTER(B),C.POINTER(B),C.POINTER(I),I,C.POINTER(I),C.POINTER(L),C.POINTER(I),C.POINTER(L),C.POINTER(B),C.POINTER(I)];anchor.restype=I
expected={};oracle_start=time.perf_counter()
for seg,regions in enumerate(segments):
    for offset,stride,n,i in regions:
        s=b"".join(source[offset+y*stride:offset+y*stride+n] for y in range(n))
        p=b"".join(reference[offset+y*stride:offset+y*stride+n] for y in range(n))
        pairs,levels,basis,norm=cpu_tables[n]
        j=bisect.bisect_left(levels,(sum(s)-sum(p))/(n*n))
        choices=sorted(set(pairs[max(0,j-2):min(len(pairs),j+3)]+[(0,0)]))
        flat=(I*(len(choices)*2))(*(v for pair in choices for v in pair))
        chosen=I();err=L();rec=(B*(n*n))();ac=(I*15)()
        assert anchor(n,(B*len(s)).from_buffer_copy(s),(B*len(p)).from_buffer_copy(p),flat,len(choices),basis,norm,C.byref(chosen),C.byref(err),rec,ac)==0
        assert 0<=chosen.value<len(choices)
        expected[(seg,i)]=struct.pack("<19i",i,0,choices[chosen.value][1],err.value,*ac)+bytes(rec)
oracle_ms=(time.perf_counter()-oracle_start)*1000
kernel=pathlib.Path(__file__).with_name("resident-prepare-sm70.cu").read_bytes()
cubin=m.compile_kernel(kernel);(outdir/"resident-prepare.cubin").write_bytes(cubin)
def blob(values,kind):return array.array(kind,values).tobytes()
records=[]
# Each arm uses one context and one upload of each entire input pool.
# The mixed arm interleaves independent segments in the same CTA grid,
# not separate CUDA processes, nor a claim of full concurrent GOP encode.
serial=[(seg,*r) for seg,rs in enumerate(segments) for r in rs]
mixed=[]
for j in range(max(map(len,segments))):
    for seg,rs in enumerate(segments):
        if j<len(rs):mixed.append((seg,*rs[j]))
assert sorted(serial)==sorted(mixed)
with m.Device(cubin) as d:
    fn=d.function("prepare_regions_sm70")
    data=[bytes(source),bytes(reference),blob(tables,"i"),blob(bases,"i"),blob(norms,"q")]
    cap=512;stride=4172
    ptrs=d.reserve([len(b) for b in data]+[cap*16,cap*stride])
    t=time.perf_counter()
    for p,b in zip(ptrs,data):d.upload(p,b)
    upload_ms=(time.perf_counter()-t)*1000
    for arm,order,chunk in (("serial256",serial,256),("mixed256",mixed,256),("mixed512",mixed,512)):
        attrs={};events=[d.event(),d.event()]
        compute_ms=0;host_ms=0;total=0;cross_segment_batches=0;digest=hashlib.sha256()
        for start in range(0,len(order),chunk):
            batch=order[start:start+chunk];n=len(batch)
            cross_segment_batches+=len({r[0] for r in batch})>1
            wire=b"".join(struct.pack("<4I",*r[1:]) for r in batch)
            t=time.perf_counter();d.upload(ptrs[5],wire)
            d.memset(ptrs[6],0,n*stride)
            d.record(events[0],None)
            d.invoke(fn,n,128,[*ptrs[:5],ptrs[5],ptrs[6],U(n)] if False else [ptrs[0],ptrs[1],ptrs[5],ptrs[2],ptrs[3],ptrs[4],ptrs[6],U(n)])
            d.record(events[1],None);d.event_sync(events[1]);elapsed=m.F();d.elapsed(C.byref(elapsed),*events);compute_ms+=elapsed.value
            raw=d.download(ptrs[6],n*stride);host_ms+=(time.perf_counter()-t)*1000
            for k,(seg,offset,row,nshape,i) in enumerate(batch):
                actual=raw[k*stride:k*stride+76+nshape*nshape]
                assert actual==expected[(seg,i)],(arm,seg,i,nshape,struct.unpack_from("<4i",actual),struct.unpack_from("<4i",expected[(seg,i)]))
                total+=1;digest.update(actual)
        for key,code in (("registers",4),("local_bytes_per_thread",3),("shared_bytes_per_block",1)):
            val=I();d.func_attr(C.byref(val),code,fn);attrs[key]=val.value
        records.append(dict(arm=arm,regions=total,chunk=chunk,launches=(len(order)+chunk-1)//chunk,mixed_batches=cross_segment_batches,kernel_event_ms=compute_ms,checked_transfer_launch_download_ms=host_ms,descriptor_h2d_bytes=total*16,result_d2h_bytes=total*stride,output_digest_ordered=digest.hexdigest(),attrs=attrs))
        print(json.dumps(records[-1]),flush=True)
    peak=d.peak;scratch=d.scratch_peak_bound;hw=d.hardware_profile
receipt=dict(status="PASS",segments=manifest,oracle_ms=oracle_ms,source_reference_uploads=2,source_reference_bytes=len(source)+len(reference),static_table_bytes=sum(map(len,data[2:])),initial_upload_ms=upload_ms,records=records,peak_device_allocation=peak,peak_conservative_with_scratch=scratch,hardware=hw,cleanup_errors=d.cleanup_errors,context_destroyed=d.context_destroyed,cubin_sha256=sha(cubin),kernel_sha256=sha(kernel))
assert d.context_destroyed and not d.cleanup_errors
(outdir/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n");print(json.dumps(receipt),flush=True)
