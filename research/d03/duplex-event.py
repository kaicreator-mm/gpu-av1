import ctypes as C, time, statistics, json
I=C.c_int;U=C.c_uint;V=C.c_void_p;P=C.POINTER;Z=C.c_size_t;D=C.c_uint64;F=C.c_float
d=C.CDLL("libcuda.so.1")
def fn(n,types):
 f=getattr(d,n);f.argtypes=types;f.restype=I
 def call(*a):
  r=f(*a)
  if r:raise RuntimeError(f"{n}={r}")
 return call
init=fn("cuInit",[U]);getdev=fn("cuDeviceGet",[P(I),I]);attr=fn("cuDeviceGetAttribute",[P(I),I,I]);mkctx=fn("cuCtxCreate_v2",[P(V),U,I]);rmctx=fn("cuCtxDestroy_v2",[V])
alloc=fn("cuMemAlloc_v2",[P(D),Z]);free=fn("cuMemFree_v2",[D]);ha=fn("cuMemAllocHost_v2",[P(V),Z]);hf=fn("cuMemFreeHost",[V])
h2d=fn("cuMemcpyHtoD_v2",[D,V,Z]);ah2d=fn("cuMemcpyHtoDAsync_v2",[D,V,Z,V]);ad2h=fn("cuMemcpyDtoHAsync_v2",[V,D,Z,V]);sync=fn("cuCtxSynchronize",[])
sc=fn("cuStreamCreate",[P(V),U]);sd=fn("cuStreamDestroy_v2",[V]);ec=fn("cuEventCreate",[P(V),U]);er=fn("cuEventRecord",[V,V]);es=fn("cuEventSynchronize",[V]);ed=fn("cuEventDestroy_v2",[V]);wait=fn("cuStreamWaitEvent",[V,V,U])
init(0);dev=I();getdev(C.byref(dev),0);eng=I();attr(C.byref(eng),40,dev);print("ASYNC_ENGINE_COUNT",eng.value,flush=True)
ctx=V();mkctx(C.byref(ctx),0,dev)
def stats(x):return dict(median=round(statistics.median(x),3),min=round(min(x),3),max=round(max(x),3))
try:
 for size in [65536,1048576,8388608,33554432]:
  # Two independent device buffers, two pinned host buffers; total pinned <=64 MiB.
  src=V();dst=V();a=D();b=D();s1=V();s2=V();e1=V();e2=V()
  try:
   ha(C.byref(src),size);ha(C.byref(dst),size);alloc(C.byref(a),size);alloc(C.byref(b),size)
   sc(C.byref(s1),1);sc(C.byref(s2),1);ec(C.byref(e1),2);ec(C.byref(e2),2)
   C.memset(src,0x29,size);h2d(b,src,size);C.memset(src,0x6d,size);C.memset(dst,0,size)
   n=128 if size<=65536 else 64 if size<=1048576 else 16 if size<=8388608 else 4
   # Same byte count in each test; no inter-stream dependency, no reads of a until finish.
   def single():
    for _ in range(n):ah2d(a,src,size,s1);ad2h(dst,b,size,s1)
    er(e1,s1);es(e1)
   def duplex():
    for _ in range(n):ah2d(a,src,size,s1);ad2h(dst,b,size,s2)
    er(e1,s1);er(e2,s2);es(e1);es(e2)
   results={}
   for name,f in [("single",single),("duplex",duplex)]:
    f();xs=[]
    for _ in range(5):
     t=time.perf_counter_ns();f();xs.append((time.perf_counter_ns()-t)/1000)
    assert C.string_at(dst,size)==b"\x29"*size
    # Verify actual H2D destination independently after measured interval.
    ad2h(dst,a,size,s1);er(e1,s1);es(e1);assert C.string_at(dst,size)==b"\x6d"*size
    results[name]=stats(xs)
   print(json.dumps(dict(bytes_per_direction=size,operations_per_direction=n,repeats=5,single_us=results["single"],duplex_us=results["duplex"],single_aggregate_GBps=round(2*n*size/results["single"]["median"]/1000,3),duplex_aggregate_GBps=round(2*n*size/results["duplex"]["median"]/1000,3),ratio=round(results["single"]["median"]/results["duplex"]["median"],3))),flush=True)
  finally:
   sync()
   if e2.value:ed(e2)
   if e1.value:ed(e1)
   if s2.value:sd(s2)
   if s1.value:sd(s1)
   if b.value:free(b)
   if a.value:free(a)
   if dst.value:hf(dst)
   if src.value:hf(src)
 # Dependency check across streams: event orders producer copy then consumer copy.
 size=1048576;src=V();dst=V();a=D();s1=V();s2=V();e1=V();e2=V()
 try:
  ha(C.byref(src),size);ha(C.byref(dst),size);alloc(C.byref(a),size);sc(C.byref(s1),1);sc(C.byref(s2),1);ec(C.byref(e1),2);ec(C.byref(e2),2)
  for i in range(32):
   C.memset(src,i+1,size);C.memset(dst,0,size)
   ah2d(a,src,size,s1);er(e1,s1);wait(s2,e1,0);ad2h(dst,a,size,s2);er(e2,s2);es(e2)
   assert C.string_at(dst,size)==bytes([i+1])*size
  print("CROSS_STREAM_EVENT_DEPENDENCY_PASS 32/32",flush=True)
 finally:
  sync()
  if e2.value:ed(e2)
  if e1.value:ed(e1)
  if s2.value:sd(s2)
  if s1.value:sd(s1)
  if a.value:free(a)
  if dst.value:hf(dst)
  if src.value:hf(src)
finally:rmctx(ctx)
print("D03_DUPLEX_DIAGNOSTIC_COMPLETE",flush=True)
