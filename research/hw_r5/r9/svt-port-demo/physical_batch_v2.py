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
 for n in [64,256,1024]:
  t=time.perf_counter_ns();s=bytearray();r=bytearray();q=bytearray();candidates=0;pixels=0
  for j in range(n):
   bw,bh=[(8,8),(16,8),(16,16),(32,16),(32,32),(64,32),(64,64),(4,4)][j%8]
   sw,sh=[(8,8),(13,7),(16,9),(24,12)][(j//8)%4]
   skip=int(j%5==0 and bw==16);ss=bw+32;raws=sw+bw+64;rs=raws*(2 if j%3==0 else 1)
   ox=80+(j*47)%1400;oy=80+(j*13)%700
   a=bytearray(ss*bh+64);b=bytearray(raws*(sh+bh*2+4)+64);f=frames[j%2];g=frames[j%2+1]
   for y in range(bh):a[y*ss:y*ss+bw]=f[(oy+y)*1920+ox:(oy+y)*1920+ox+bw]
   for y in range(sh+bh*2+4):
    off=(oy-8+y)*1920+ox-8;b[y*raws:y*raws+raws]=g[off:off+raws]
   q+=struct.pack('<10I',len(s),len(r),ss,rs,raws,bw,bh,sw,sh,skip);s+=a;r+=b
   k=sw*(sh//2 if skip else sh);candidates+=k;pixels+=k*bw*bh
  hs,hr,hq=map(buffer,[s,r,q]);ho=C.create_string_buffer(n*12);expected=C.create_string_buffer(n*12);sz=U(n)
  packing=(time.perf_counter_ns()-t)/1e6
  ds,dr,dq,do=[mem(z) for z in [len(s),len(r),len(q),n*12]]
  try:
   def host(threads=1):assert cpu.run_batch(hs,hr,hq,expected,n,threads)==0
   host();gold=expected.raw;host8=lambda:host(8)
   def upload():
    for p,b in [(ds,hs),(dr,hr),(dq,hq)]:ck(h2d(p,b,len(b)))
   argv=args(ds,dr,dq,do,sz)
   def kernel():ck(launch(fn,n,1,1,256,1,1,0,None,argv,None))
   def resident():kernel();ck(d2h(ho,do,n*12))
   def full():upload();resident()
   full();assert ho.raw==gold,('ME mismatch',n,next((i for i,(a,b) in enumerate(zip(ho.raw,gold)) if a!=b),None))
   # Repeat all arms alternately to reduce time-order bias; synchronous CPU/GPU result available.
   host8();assert expected.raw==gold
   for _ in range(3):resident()
   c1,a1=median(host);c8,a8=median(host8);res,ar=median(resident);tot,at=median(full)
   # Event measures kernel only, no host transfer, 20 consecutive resident launches.
   ck(record(ea,None))
   for _ in range(20):kernel()
   ck(record(eb,None));ck(eventsync(eb));ms=C.c_float();ck(elapsed(C.byref(ms),ea,eb))
   assert ho.raw==gold and expected.raw==gold
   row=dict(n=n,candidates=candidates,pixels=pixels,bytes_h2d=len(s)+len(r)+len(q),bytes_d2h=n*12,packing_ms=packing,avx1_ms=c1,avx8_ms=c8,gpu_kernel_ms=ms.value/20,gpu_resident_ms=res,gpu_roundtrip_ms=tot,ratio_resident_vs_avx1=c1/res,ratio_roundtrip_vs_avx1=c1/tot,ratio_resident_vs_avx8=c8/res,exact=True,sha=hashlib.sha256(gold).hexdigest(),samples=dict(avx1=a1,avx8=a8,resident=ar,roundtrip=at))
   rows.append(row);print('ME_RESULT',json.dumps(row),flush=True)
  finally:
   for p in [ds,dr,dq,do]:ck(free(p))
 # Physical EOB equivalence for 2048 independent synthetic TXBs, varying scans and shifts.
 rng=random.Random(90210);N=2048;co=[];qc=[];dqc=[];sc=[];jobs=[];expq=[];expd=[];expe=[]
 for j in range(N):
  n=[16,64,256,1024][j%4];shift=j%3;scan=list(range(n));rng.shuffle(scan);dq0,dq1=[rng.randint(1,2048) for _ in range(2)]
  a=[rng.randint(-4096,4096) for _ in range(n)];q=[rng.randint(-4,4) for _ in range(n)];d=[x*((dq0 if i==0 else dq1)>>shift) for i,x in enumerate(q)];end=rng.randrange(n+1)
  for i in scan[end:]:q[i]=d[i]=0
  if j%8==0:a=[0]*n
  jobs.extend([len(co),len(sc),end,shift,dq0,dq1]);co.extend(a);qc.extend(q);dqc.extend(d);sc.extend(scan)
  last=next((i+1 for i in range(end-1,-1,-1) if q[scan[i]] and (abs(a[scan[i]])<<(1+shift)) >= (lambda z:z+((z*70+64)>>7))(dq0 if scan[i]==0 else dq1)),0)
  for i in scan[last:end]:q[i]=d[i]=0
  expq.extend(q);expd.extend(d);expe.append(last)
 import array
 hs=[buffer(array.array(t,v).tobytes()) for t,v in [('i',co),('i',qc),('i',dqc),('h',sc),('I',jobs)]]
 ho=C.create_string_buffer(N*4);bufs=[mem(len(b)) for b in hs]+[mem(len(ho))]
 try:
  for p,b in zip(bufs,hs):ck(h2d(p,b,len(b)))
  count=U(N);argv=args(*bufs,count);ck(launch(eobfn,(N+7)//8,1,1,256,1,1,0,None,argv,None));ck(d2h(ho,bufs[-1],len(ho)))
  for ix,exp in [(1,expq),(2,expd)]:
   out=C.create_string_buffer(len(hs[ix]));ck(d2h(out,bufs[ix],len(out)));assert out.raw==array.array('i',exp).tobytes()
  assert ho.raw==array.array('I',expe).tobytes()
  print('EOB_GPU_EXACT',N,len(co),sum(x==0 for x in expe),flush=True)
 finally:
  for p in bufs:ck(free(p))
 ck(eventdestroy(ea));ck(eventdestroy(eb))
 P('physical_results_v2.json').write_text(json.dumps(rows,indent=2))
 print('PHYSICAL_BATCH_PASS',flush=True)
finally:ck(destroy(ctx))
