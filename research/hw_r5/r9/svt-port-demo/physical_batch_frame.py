import ctypes as C, os, pathlib, subprocess, time, statistics, json, hashlib, random, struct
P=pathlib.Path;root=P.cwd()
U=C.c_uint32;D=C.c_uint64;V=C.c_void_p;Z=C.c_size_t
def sha(p):return hashlib.sha256(P(p).read_bytes()).hexdigest()
svt=root/'libSvtAv1Enc.so.2.3.0'
assert sha(svt)=='87d48beb8ca332646df2ec35e76a0511a17b1b7cc452d04d777054aac2ceead2'
assert sha('batch_kernels_v2.ptx')=='604d237ca366a4ae884fafa9b4212d5b154059faeb47c77397803850d8768bf5'
symbols={}
for line in subprocess.check_output(['nm','-an',str(svt)],text=True).splitlines():
 p=line.split()
 if len(p)==3 and p[2] in ['svt_av1_enc_init_handle','svt_sad_loop_kernel_avx2_intrin']:symbols[p[2]]=int(p[0],16)
assert len(symbols)==2 and 'avx2' in P('/proc/cpuinfo').read_text()
cpu=C.CDLL(str(root/'avx_batch.so'));cpu.bind_svt.argtypes=[C.c_char_p,Z,Z];cpu.run_batch.argtypes=[V,V,V,V,U,U]
assert cpu.bind_svt(os.fsencode(svt),symbols['svt_av1_enc_init_handle'],symbols['svt_sad_loop_kernel_avx2_intrin'])==0
# Only historical admitted BBB tuning material; construct independent windows, not live SVT traces.
video='/home/cc/media/hw-r5-r5-b00-tuning/bbb-full.mp4'
raw=subprocess.check_output(['ffmpeg','-nostdin','-v','error','-threads','1','-ss','2','-i',video,'-frames:v','3','-vf','scale=1920:1080,format=gray','-f','rawvideo','-'],timeout=25)
assert len(raw)==3*1920*1080
frames=[raw[i*1920*1080:(i+1)*1920*1080] for i in range(3)]
print('SOURCE',hashlib.sha256(raw).hexdigest(),flush=True)
cu=C.CDLL('libcuda.so.1')
def bind(n,a):
 f=getattr(cu,n);f.argtypes=a;f.restype=C.c_int;return f
def ck(rc):
 if rc:raise RuntimeError('CUDA rc='+str(rc))
init=bind('cuInit',[U]);device=bind('cuDeviceGet',[C.POINTER(C.c_int),C.c_int]);create=bind('cuCtxCreate_v2',[C.POINTER(V),U,C.c_int]);destroy=bind('cuCtxDestroy_v2',[V]);load=bind('cuModuleLoadData',[C.POINTER(V),V]);get=bind('cuModuleGetFunction',[C.POINTER(V),V,C.c_char_p]);alloc=bind('cuMemAlloc_v2',[C.POINTER(D),Z]);free=bind('cuMemFree_v2',[D]);h2d=bind('cuMemcpyHtoD_v2',[D,V,Z]);d2h=bind('cuMemcpyDtoH_v2',[V,D,Z]);launch=bind('cuLaunchKernel',[V,U,U,U,U,U,U,U,V,C.POINTER(V),V]);sync=bind('cuCtxSynchronize',[])
eventcreate=bind('cuEventCreate',[C.POINTER(V),U]);record=bind('cuEventRecord',[V,V]);eventsync=bind('cuEventSynchronize',[V]);elapsed=bind('cuEventElapsedTime',[C.POINTER(C.c_float),V,V]);eventdestroy=bind('cuEventDestroy_v2',[V])
ck(init(0));d=C.c_int();ck(device(C.byref(d),0));ctx=V();ck(create(C.byref(ctx),0,d))
def mem(n):
 p=D();ck(alloc(C.byref(p),n));return p
def args(*v):return (V*len(v))(*(C.cast(C.byref(x),V) for x in v))
def buffer(x):return C.create_string_buffer(bytes(x),len(x))
def median(fn,k=7):
 a=[]
 for i in range(k):
  t=time.perf_counter_ns();fn();a.append((time.perf_counter_ns()-t)/1e6)
 return statistics.median(a),a
rows=[]
try:
 mod=V();ptx=C.create_string_buffer(P('batch_kernels_v2.ptx').read_bytes());ck(load(C.byref(mod),ptx))
 fn=V();ck(get(C.byref(fn),mod,b'me_batch'));eobfn=V();ck(get(C.byref(eobfn),mod,b'eob_batch'))
 ea=V();eb=V();ck(eventcreate(C.byref(ea),0));ck(eventcreate(C.byref(eb),0))
 # One shared resident frame arena; source and reference point into same actual backing.
 hf=buffer(raw);df=mem(len(raw))
 ck(h2d(df,hf,len(raw)))
 try:
  for n in [64,256,1024,4096,8192]:
   t=time.perf_counter_ns();q=bytearray();candidates=0;pixels=0
   for j in range(n):
    bw,bh=[(8,8),(16,8),(16,16),(32,16),(32,32),(64,32),(64,64),(4,4)][j%8]
    sw,sh=[(8,8),(13,7),(16,9),(24,12)][(j//8)%4]
    skip=int(j%5==0 and bw==16);ss=raws=1920;rs=1920*(2 if j%3==0 else 1)
    ox=80+(j*47)%1400;oy=80+(j*13)%700;so=(j%2)*1920*1080+oy*1920+ox;ro=(j%2+1)*1920*1080+(oy-8)*1920+ox-8
    q+=struct.pack('<10I',so,ro,ss,rs,raws,bw,bh,sw,sh,skip)
    k=sw*(sh//2 if skip else sh);candidates+=k;pixels+=k*bw*bh
   hq=buffer(q);ho=C.create_string_buffer(n*12);expected=C.create_string_buffer(n*12);sz=U(n)
   planning=(time.perf_counter_ns()-t)/1e6
   dq,do=mem(len(q)),mem(n*12)
   try:
    def host(threads=1):assert cpu.run_batch(hf,hf,hq,expected,n,threads)==0
    host();gold=expected.raw;host8=lambda:host(8)
    ck(h2d(dq,hq,len(q)));argv=args(df,df,dq,do,sz)
    def kernel():ck(launch(fn,n,1,1,256,1,1,0,None,argv,None))
    def resident():kernel();ck(d2h(ho,do,n*12))
    def descriptor_roundtrip():ck(h2d(dq,hq,len(q)));resident()
    def full():ck(h2d(df,hf,len(raw)));descriptor_roundtrip()
    full();assert ho.raw==gold,('ME mismatch',n);host8();assert expected.raw==gold
    for _ in range(3):resident()
    c1,a1=median(host);c8,a8=median(host8);res,ar=median(resident);desc,ad=median(descriptor_roundtrip);tot,at=median(full)
    ck(record(ea,None))
    for _ in range(20):kernel()
    ck(record(eb,None));ck(eventsync(eb));ms=C.c_float();ck(elapsed(C.byref(ms),ea,eb))
    assert ho.raw==gold and expected.raw==gold
    row=dict(n=n,candidates=candidates,pixels=pixels,frame_bytes_once=len(raw),descriptor_bytes=len(q),bytes_d2h=n*12,planning_ms=planning,avx1_ms=c1,avx8_ms=c8,gpu_kernel_ms=ms.value/20,gpu_resident_ms=res,gpu_descriptor_roundtrip_ms=desc,gpu_frame_roundtrip_ms=tot,ratio_desc_vs_avx1=c1/desc,ratio_desc_vs_avx8=c8/desc,exact=True,sha=hashlib.sha256(gold).hexdigest(),samples=dict(avx1=a1,avx8=a8,resident=ar,descriptor=ad,frame_roundtrip=at))
    rows.append(row);print('FRAME_ME_RESULT',json.dumps(row),flush=True)
   finally:ck(free(dq));ck(free(do))
 finally:ck(free(df))
 ck(eventdestroy(ea));ck(eventdestroy(eb))
 P('physical_results_frame.json').write_text(json.dumps(rows,indent=2))
 print('PHYSICAL_FRAME_BATCH_PASS',flush=True)
finally:ck(destroy(ctx))
