import ctypes as C,sys
I=C.c_int;U=C.c_uint;V=C.c_void_p;P=C.POINTER;Z=C.c_size_t;D=C.c_uint64;S=C.c_char_p
nv=C.CDLL("libnvrtc.so.12");d=C.CDLL("libcuda.so.1")
def call(lib,n,args,*v):
 f=getattr(lib,n);f.argtypes=args;f.restype=I
 rc=f(*v)
 if rc:raise RuntimeError(f"{n}={rc}")
mode=sys.argv[1]
assert mode in ("memcheck","initcheck")
# Bounded one-thread read-only defect; valid destination, no out-of-bounds write.
idx=1 if mode=="memcheck" else 0
src=f'extern "C" __global__ void probe(const volatile unsigned* a,unsigned* b){{b[0]=a[{idx}];}}'.encode()
prog=V();call(nv,"nvrtcCreateProgram",[P(V),S,S,I,P(S),P(S)],C.byref(prog),src,b"negative.cu",0,None,None)
try:
 opts=(S*2)(b"--gpu-architecture=compute_70",b"--generate-line-info")
 call(nv,"nvrtcCompileProgram",[V,I,P(S)],prog,2,opts);n=Z();call(nv,"nvrtcGetPTXSize",[V,P(Z)],prog,C.byref(n));buf=C.create_string_buffer(n.value);call(nv,"nvrtcGetPTX",[V,V],prog,buf)
finally:call(nv,"nvrtcDestroyProgram",[P(V)],C.byref(prog))
call(d,"cuInit",[U],0);dev=I();call(d,"cuDeviceGet",[P(I),I],C.byref(dev),0)
ctx=V();call(d,"cuCtxCreate_v2",[P(V),U,I],C.byref(ctx),0,dev)
mod=V();a=D();b=D()
try:
 call(d,"cuModuleLoadData",[P(V),V],C.byref(mod),buf);f=V();call(d,"cuModuleGetFunction",[P(V),V,S],C.byref(f),mod,b"probe")
 for x in (a,b):call(d,"cuMemAlloc_v2",[P(D),Z],C.byref(x),4)
 if mode=="memcheck":call(d,"cuMemsetD32_v2",[D,U,Z],a,123,1)
 params=(V*2)(C.cast(C.byref(a),V),C.cast(C.byref(b),V))
 call(d,"cuLaunchKernel",[V,U,U,U,U,U,U,U,V,P(V),P(V)],f,1,1,1,1,1,1,0,None,params,None)
 call(d,"cuCtxSynchronize",[])
finally:
 for x in (b,a):
  if x.value:call(d,"cuMemFree_v2",[D],x)
 if mod.value:call(d,"cuModuleUnload",[V],mod)
 call(d,"cuCtxDestroy_v2",[V],ctx)
print("NEGATIVE_CONTROL_RETURNED")
