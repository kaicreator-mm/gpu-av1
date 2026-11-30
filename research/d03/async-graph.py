import ctypes as C, time, statistics,json
d=C.CDLL("libcuda.so.1")
I=C.c_int;U=C.c_uint;V=C.c_void_p;P=C.POINTER;Z=C.c_size_t;D=C.c_uint64;F=C.c_float
def fn(n,types):
 f=getattr(d,n);f.argtypes=types;f.restype=I
 def call(*a):
  r=f(*a)
  if r:raise RuntimeError(f"{n}: {r}")
 return call
init=fn("cuInit",[U]);getdev=fn("cuDeviceGet",[P(I),I]);mkctx=fn("cuCtxCreate_v2",[P(V),U,I]);rmctx=fn("cuCtxDestroy_v2",[V])
alloc=fn("cuMemAlloc_v2",[P(D),Z]);free=fn("cuMemFree_v2",[D]);ha=fn("cuMemAllocHost_v2",[P(V),Z]);hf=fn("cuMemFreeHost",[V])
h2d=fn("cuMemcpyHtoD_v2",[D,V,Z]);d2h=fn("cuMemcpyDtoH_v2",[V,D,Z]);ah2d=fn("cuMemcpyHtoDAsync_v2",[D,V,Z,V]);ad2h=fn("cuMemcpyDtoHAsync_v2",[V,D,Z,V]);sync=fn("cuCtxSynchronize",[])
sc=fn("cuStreamCreate",[P(V),U]);ss=fn("cuStreamSynchronize",[V]);sd=fn("cuStreamDestroy_v2",[V])
load=fn("cuModuleLoadData",[P(V),V]);unload=fn("cuModuleUnload",[V]);getfn=fn("cuModuleGetFunction",[P(V),V,C.c_char_p]);launch=fn("cuLaunchKernel",[V,U,U,U,U,U,U,U,V,P(V),P(V)])
gc=fn("cuGraphCreate",[P(V),U]);gd=fn("cuGraphDestroy",[V])
class Params(C.Structure):
 _fields_=[("func",V),("gridDimX",U),("gridDimY",U),("gridDimZ",U),("blockDimX",U),("blockDimY",U),("blockDimZ",U),("sharedMemBytes",U),("kernelParams",P(V)),("extra",P(V))]
add=fn("cuGraphAddKernelNode",[P(V),V,P(V),Z,P(Params)])
inst=fn("cuGraphInstantiateWithFlags",[P(V),V,C.c_ulonglong])
gl=fn("cuGraphLaunch",[V,V]);ge=fn("cuGraphExecDestroy",[V])
init(0);dev=I();getdev(C.byref(dev),0);ctx=V();mkctx(C.byref(ctx),0,dev)
def stats(xs):return dict(median=round(statistics.median(xs),4),min=round(min(xs),4),max=round(max(xs),4))
def measure(op,n):
 a=[]
 for _ in range(3):
  t=time.perf_counter_ns()
  for i in range(n):op()
  a.append((time.perf_counter_ns()-t)/n/1000)
 return stats(a)
try:
 stream=V();sc(C.byref(stream),0)
 try:
  for size in [4096,65536,1048576]:
   ptr=D();src=V();dst=V()
   alloc(C.byref(ptr),size);ha(C.byref(src),size);ha(C.byref(dst),size)
   try:
    C.memset(src,0x37,size);C.memset(dst,0,size)
    def serial():
     for i in range(64):h2d(ptr,src,size);d2h(dst,ptr,size)
    def batch():
     for i in range(64):ah2d(ptr,src,size,stream);ad2h(dst,ptr,size,stream)
     ss(stream)
    serial();batch();assert C.string_at(dst,size)==b"\x37"*size
    a=measure(serial,4);b=measure(batch,4)
    assert C.string_at(dst,size)==b"\x37"*size
    print(json.dumps(dict(bytes_per_copy=size,roundtrips=64,serial_batch_us=a,async_batch_us=b,ratio=round(a["median"]/b["median"],3))),flush=True)
   finally:hf(dst);hf(src);free(ptr)
  ptx=b""" .version 6.0
.target sm_70
.address_size 64
.visible .entry bump(.param .u64 dst) {
.reg .u32 %r<3>;
.reg .u64 %rd<2>;
ld.param.u64 %rd1,[dst];
ld.global.u32 %r1,[%rd1];
add.u32 %r2,%r1,1;
st.global.u32 [%rd1],%r2;
ret;
}
"""
  mod=V();load(C.byref(mod),C.cast(C.c_char_p(ptx),V))
  ptr=D();alloc(C.byref(ptr),4)
  try:
   f=V();getfn(C.byref(f),mod,b"bump")
   arg=(V*1)(C.cast(C.byref(ptr),V))
   zero=U(0);out=U()
   for k in [1,16,64,256]:
    graph=V();ex=V();gc(C.byref(graph),0)
    try:
     param=Params(f,1,1,1,1,1,1,0,arg,None)
     prev=V()
     for i in range(k):
      node=V();deps=(V*1)(prev) if i else None
      add(C.byref(node),graph,deps,1 if i else 0,C.byref(param));prev=node
     t=time.perf_counter_ns();inst(C.byref(ex),graph,0);instantiate=(time.perf_counter_ns()-t)/1000
     try:
      def host():
       for i in range(k):launch(f,1,1,1,1,1,1,0,stream,arg,None)
       ss(stream)
      def graphcall():gl(ex,stream);ss(stream)
      h2d(ptr,C.cast(C.byref(zero),V),4);host();d2h(C.cast(C.byref(out),V),ptr,4);assert out.value==k
      h2d(ptr,C.cast(C.byref(zero),V),4);graphcall();d2h(C.cast(C.byref(out),V),ptr,4);assert out.value==k
      n=100 if k<=64 else 30
      h2d(ptr,C.cast(C.byref(zero),V),4);a=measure(host,n);d2h(C.cast(C.byref(out),V),ptr,4);assert out.value==3*n*k
      h2d(ptr,C.cast(C.byref(zero),V),4);b=measure(graphcall,n);d2h(C.cast(C.byref(out),V),ptr,4);assert out.value==3*n*k
      print(json.dumps(dict(graph_nodes=k,instantiate_us=round(instantiate,3),host_batch_us=a,graph_batch_us=b,speedup=round(a["median"]/b["median"],3),repeats=3,batches_per_repeat=n)),flush=True)
     finally:ge(ex)
    finally:gd(graph)
  finally:free(ptr);unload(mod)
 finally:sd(stream)
finally:rmctx(ctx)
print("D03_GRAPH_DIAGNOSTIC_COMPLETE",flush=True)
