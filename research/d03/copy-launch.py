import ctypes as C, time, statistics, json
d=C.CDLL("libcuda.so.1")
I=C.c_int; U=C.c_uint; V=C.c_void_p; P=C.POINTER; Z=C.c_size_t; D=C.c_uint64; F=C.c_float
def fn(n,types):
 f=getattr(d,n); f.argtypes=types; f.restype=I
 def call(*a):
  rc=f(*a)
  if rc: raise RuntimeError(f"{n}={rc}")
 return call
init=fn("cuInit",[U]);getdev=fn("cuDeviceGet",[P(I),I]);mkctx=fn("cuCtxCreate_v2",[P(V),U,I]);rmctx=fn("cuCtxDestroy_v2",[V])
alloc=fn("cuMemAlloc_v2",[P(D),Z]);free=fn("cuMemFree_v2",[D]);hostalloc=fn("cuMemAllocHost_v2",[P(V),Z]);hostfree=fn("cuMemFreeHost",[V])
h2d=fn("cuMemcpyHtoD_v2",[D,V,Z]);d2h=fn("cuMemcpyDtoH_v2",[V,D,Z]);sync=fn("cuCtxSynchronize",[])
load=fn("cuModuleLoadData",[P(V),V]);unload=fn("cuModuleUnload",[V]);getfn=fn("cuModuleGetFunction",[P(V),V,C.c_char_p])
launch=fn("cuLaunchKernel",[V,U,U,U,U,U,U,U,V,P(V),P(V)])
evtnew=fn("cuEventCreate",[P(V),U]);evtrec=fn("cuEventRecord",[V,V]);evtsync=fn("cuEventSynchronize",[V]);elapsed=fn("cuEventElapsedTime",[P(F),V,V]);evtdel=fn("cuEventDestroy_v2",[V])
init(0); dev=I();getdev(C.byref(dev),0)
ctx=V();mkctx(C.byref(ctx),0,dev)
def stats(xs):return dict(median=round(statistics.median(xs),4),min=round(min(xs),4),max=round(max(xs),4))
def wall(op,n):
 t=time.perf_counter_ns()
 for _ in range(n):op()
 return (time.perf_counter_ns()-t)/n/1000
try:
 for size in [4096,65536,1048576,8388608,33554432,67108864]:
  ptr=D();alloc(C.byref(ptr),size)
  try:
   for kind in ["pageable","pinned"]:
    host=V();buf=None
    if kind=="pinned":hostalloc(C.byref(host),size)
    else:buf=C.create_string_buffer(size);host=C.cast(buf,V)
    try:
     C.memset(host,0x5a,size);h2d(ptr,host,size);sync()
     n=64 if size<=65536 else 16 if size<=1048576 else 4
     a=[wall(lambda:h2d(ptr,host,size),n) for _ in range(3)]
     C.memset(host,0,size);d2h(host,ptr,size);sync()
     assert C.string_at(host,size)==b"\x5a"*size
     b=[wall(lambda:d2h(host,ptr,size),n) for _ in range(3)]
     print(json.dumps(dict(bytes=size,host=kind,repeats=3,copies_per_repeat=n,h2d_us=stats(a),d2h_us=stats(b),h2d_GBps=round(size/statistics.median(a)/1000,3),d2h_GBps=round(size/statistics.median(b)/1000,3)),sort_keys=True),flush=True)
    finally:
     if kind=="pinned":hostfree(host)
  finally:free(ptr)
 mod=V();ptx=b""" .version 6.0
.target sm_70
.address_size 64
.visible .entry ping() { ret; }
"""
 load(C.byref(mod),C.cast(C.c_char_p(ptx),V))
 try:
  f=V();getfn(C.byref(f),mod,b"ping")
  def run():launch(f,1,1,1,32,1,1,0,None,None,None)
  for i in range(50):run()
  sync()
  st=V();en=V();evtnew(C.byref(st),0);evtnew(C.byref(en),0)
  try:
   batch=[];device=[];serial=[]
   for _ in range(3):
    n=1000;t=time.perf_counter_ns();evtrec(st,None)
    for i in range(n):run()
    evtrec(en,None);evtsync(en)
    batch.append((time.perf_counter_ns()-t)/n/1000)
    ms=F();elapsed(C.byref(ms),st,en);device.append(ms.value*1000/n)
    serial.append(wall(lambda:(run(),sync()),100))
   print(json.dumps(dict(launch="empty_ptx",batch_size=1000,sync_each_size=100,repeats=3,host_batch_us=stats(batch),event_batch_us=stats(device),host_sync_each_us=stats(serial)),sort_keys=True),flush=True)
  finally:evtdel(en);evtdel(st)
 finally:unload(mod)
finally:rmctx(ctx)
print("D03_DIAGNOSTIC_COMPLETE",flush=True)
