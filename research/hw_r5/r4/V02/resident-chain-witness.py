"""Actual GPU-resident proposal -> inverse -> SSE chain. Scoped witness only."""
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
expected={};chain_expected={};oracle_start=time.perf_counter()
inv=lib.inverse_native_on_cpu;inv.argtypes=[C.POINTER(I),C.POINTER(I),U,I];inv.restype=I
scan=[0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5]
import os
cpu=next(iter(os.sched_getaffinity(0)));assert len(os.sched_getaffinity(0))==1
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
        q=choices[chosen.value][1];full=[q,*ac];short=full[:5]+[0]*11
        zero_sse=sum((a-b)**2 for a,b in zip(s,p))
        metadata=[];pixels=[]
        for lane,coeff in enumerate((short,full)):
            active=any(coeff[1:]) and (lane==0 or full!=short)
            if not active:metadata.extend([0,0,-1,0]);pixels.append(None);continue
            wire=(I*5123)();wire[0]=n;wire[1]=208;wire[2]=i
            tw=min(n,32)
            for pos,v in zip(scan,coeff):wire[3+pos//32*tw+pos%32]=v
            for j,v in enumerate(p):wire[1027+j]=v
            o=(I*9218)();assert inv(wire,o,1,cpu)==0 and o[0]==i
            status=o[1];assert status>=0
            r=bytes(o[5122:5122+n*n]) if not status else None
            sse=sum((a-b)**2 for a,b in zip(s,r)) if r is not None else -1
            metadata.extend([1,status,sse,int(not status and sse<=err.value)])
            pixels.append(r)
        chain_expected[(seg,i)]=(struct.pack("<29i",i,0,q,err.value,*ac,zero_sse,int(q!=0),*metadata),pixels)
oracle_ms=(time.perf_counter()-oracle_start)*1000
paths=[root/"research/g06e/inverse.cu",root/"native/modules/codec-av1/physical/include/gav1/compact_inverse_wire.hpp",pathlib.Path(__file__).with_name("compact_inverse.cu"),pathlib.Path(__file__).with_name("resident-prepare-sm70.cu"),pathlib.Path(__file__).with_name("resident-chain-sm70.cu")]
kernel=b"\n".join(p.read_bytes() for p in paths)
cubin=m.compile_kernel(kernel);(outdir/"resident-chain.cubin").write_bytes(cubin)
def blob(values,kind):return array.array(kind,values).tobytes()
order=[]
for j in range(max(map(len,segments))):
    for seg,rs in enumerate(segments):
        if j<len(rs):order.append((seg,*rs[j]))
assert len(order)==sum(map(len,segments))
records=[]
with m.Device(cubin) as d:
    prep=d.function("prepare_regions_sm70");inverse=d.function("chain_inverse");publish=d.function("chain_publish")
    data=[bytes(source),bytes(reference),blob(tables,"i"),blob(bases,"i"),blob(norms,"q")]
    cap=512;anchor_stride=4172;recon_stride=4104;summary_stride=116
    ptrs=d.reserve([len(b) for b in data]+[cap*16,cap*anchor_stride,2*cap*recon_stride,2*cap*16,cap*summary_stride])
    t=time.perf_counter()
    for p,b in zip(ptrs,data):d.upload(p,b)
    upload_ms=(time.perf_counter()-t)*1000
    a,b=d.event(),d.event()
    for chunk in (256,512,256,512,512,256):
        count=0;active=0;accepted=0;errors=0;digest=hashlib.sha256();compute_ms=0;host_ms=0;audit_ms=0;audit_bytes=0
        for start in range(0,len(order),chunk):
            batch=order[start:start+chunk];n=len(batch)
            wire=b"".join(struct.pack("<4I",*r[1:]) for r in batch)
            t=time.perf_counter();d.upload(ptrs[5],wire)
            d.memset(ptrs[6],255,n*anchor_stride);d.memset(ptrs[7],255,2*n*recon_stride);d.memset(ptrs[8],255,2*n*16);d.memset(ptrs[9],255,n*summary_stride)
            d.record(a,None)
            d.invoke(prep,n,128,[ptrs[0],ptrs[1],ptrs[5],ptrs[2],ptrs[3],ptrs[4],ptrs[6],U(n)])
            d.invoke(inverse,2*n,64,[ptrs[0],ptrs[1],ptrs[5],ptrs[6],ptrs[7],ptrs[8],U(n)])
            d.invoke(publish,n,128,[ptrs[0],ptrs[1],ptrs[5],ptrs[6],ptrs[8],ptrs[9],U(n)])
            d.record(b,None);d.event_sync(b);elapsed=m.F();d.elapsed(C.byref(elapsed),a,b);compute_ms+=elapsed.value
            raw=d.download(ptrs[9],n*summary_stride);host_ms+=(time.perf_counter()-t)*1000
            # Validation only, explicitly excluded from the narrow interval.
            t=time.perf_counter();anchors=d.download(ptrs[6],n*anchor_stride);recons=d.download(ptrs[7],2*n*recon_stride)
            audit_bytes+=len(anchors)+len(recons)
            for k,(seg,offset,row,nshape,i) in enumerate(batch):
                meta=raw[k*summary_stride:(k+1)*summary_stride];want,pixels=chain_expected[(seg,i)]
                assert meta==want,(seg,i,nshape,struct.unpack("<29i",meta),struct.unpack("<29i",want))
                aa=anchors[k*anchor_stride:k*anchor_stride+76+nshape*nshape];assert aa==expected[(seg,i)],("anchor",seg,i)
                for lane,p in enumerate(pixels):
                    on,status,sse,keep=struct.unpack_from("<4i",meta,84+16*lane);active+=on;accepted+=keep;errors+=bool(status)
                    if on:
                        pos=(2*k+lane)*recon_stride
                        assert struct.unpack_from("<2i",recons,pos)==(i,status)
                        if p is not None:assert recons[pos+8:pos+8+len(p)]==p,("recon",seg,i,lane)
                count+=1;digest.update(meta)
            audit_ms+=(time.perf_counter()-t)*1000
        records.append(dict(chunk=chunk,regions=count,active_inverse=active,accepted_inverse=accepted,arithmetic_failures=errors,launches=3*((len(order)+chunk-1)//chunk),chain_event_ms=compute_ms,narrow_interval_ms=host_ms,descriptor_h2d_bytes=count*16,summary_d2h_bytes=count*summary_stride,audit_only_d2h_bytes=audit_bytes,audit_ms=audit_ms,summary_sha256=digest.hexdigest()))
        print(json.dumps(records[-1]),flush=True)
    peak=d.peak;scratch=d.scratch_peak_bound;hw=d.hardware_profile
    attrs={}
    for name,f in (("prepare",prep),("inverse",inverse),("publish",publish)):
        attrs[name]={}
        for label,code in (("registers",4),("local_bytes_per_thread",3),("shared_bytes_per_block",1)):
            val=I();d.func_attr(C.byref(val),code,f);attrs[name][label]=val.value
receipt=dict(status="PASS",segments=manifest,oracle_ms=oracle_ms,source_reference_uploads=2,source_reference_bytes=len(source)+len(reference),static_table_bytes=sum(map(len,data[2:])),initial_upload_ms=upload_ms,records=records,peak_device_allocation=peak,peak_conservative_with_scratch=scratch,hardware=hw,attrs=attrs,cleanup_errors=d.cleanup_errors,context_destroyed=d.context_destroyed,cubin_sha256=sha(cubin),kernel_sha256=sha(kernel))
assert d.context_destroyed and not d.cleanup_errors
(outdir/"receipt.json").write_text(json.dumps(receipt,indent=2)+"\n");print(json.dumps(receipt),flush=True)
