import ctypes as C, pathlib, hashlib, json
I=C.c_int; U=C.c_uint; V=C.c_void_p; P=C.POINTER; Z=C.c_size_t; D=C.c_uint64; S=C.c_char_p
nv=C.CDLL("libnvrtc.so.12"); d=C.CDLL("libcuda.so.1")
def bind(lib,n,args):
 f=getattr(lib,n); f.argtypes=args; f.restype=I
 return f
def check(rc,n):
 if rc:raise RuntimeError(f"{n}={rc}")
def call(lib,n,args,*v):check(bind(lib,n,args)(*v),n)
maj=I();minor=I();call(nv,"nvrtcVersion",[P(I),P(I)],C.byref(maj),C.byref(minor))
print("NVRTC_VERSION",maj.value,minor.value,flush=True)
def compile(src,arch,expect_fail=False):
 prog=V()
 call(nv,"nvrtcCreateProgram",[P(V),S,S,I,P(S),P(S)],C.byref(prog),src,b"probe.cu",0,None,None)
 try:
  opts=[b"--std=c++17",b"--gpu-architecture="+arch,b"--fmad=false"]
  rc=bind(nv,"nvrtcCompileProgram",[V,I,P(S)])(prog,len(opts),(S*len(opts))(*opts))
  n=Z();call(nv,"nvrtcGetProgramLogSize",[V,P(Z)],prog,C.byref(n))
  log=C.create_string_buffer(n.value);call(nv,"nvrtcGetProgramLog",[V,V],prog,log)
  if expect_fail:
   assert rc!=0, "invalid source unexpectedly compiled"
   print("EXPECTED_COMPILE_REJECTION",rc,log.value.decode(errors="replace")[:500],flush=True)
   return
  check(rc,"nvrtcCompileProgram")
  typ="CUBIN" if arch.startswith(b"sm_") else "PTX"
  n=Z();call(nv,"nvrtcGet"+typ+"Size",[V,P(Z)],prog,C.byref(n))
  b=C.create_string_buffer(n.value);call(nv,"nvrtcGet"+typ,[V,V],prog,b)
  data=b.raw
  if typ=="CUBIN":
   assert data.startswith(b"\x7fELF")
  else:assert b".target sm_70" in data
  print(json.dumps(dict(architecture=arch.decode(),artifact=typ,bytes=len(data),sha256=hashlib.sha256(data).hexdigest(),log=log.value.decode(errors="replace"))),flush=True)
  return data
 finally:call(nv,"nvrtcDestroyProgram",[P(V)],C.byref(prog))
src=b'''
extern "C" __global__ void warp_probe(unsigned *out) {
    unsigned x=threadIdx.x+1u;
    unsigned mask=0xffffffffu;
    for (int off=16;off>0;off>>=1) x+=__shfl_down_sync(mask,x,off);
    __syncwarp(mask);
    if(threadIdx.x==0)out[blockIdx.x]=x+blockIdx.x;
}
'''
cubin=compile(src,b"sm_70");ptx=compile(src,b"compute_70")
compile(b'extern "C" __global__ void bad(){ this_is_not_a_symbol(); }',b"sm_70",True)
compile(b'extern "C" __global__ void bad(unsigned* p){p[0]=__reduce_add_sync(0xffffffffu,1u);}',b"sm_70",True)
call(d,"cuInit",[U],0);dev=I();call(d,"cuDeviceGet",[P(I),I],C.byref(dev),0)
ctx=V();call(d,"cuCtxCreate_v2",[P(V),U,I],C.byref(ctx),0,dev)
try:
 for name,data in [("CUBIN",cubin),("PTX",ptx)]:
  mod=V();buf=C.create_string_buffer(data)
  call(d,"cuModuleLoadData",[P(V),V],C.byref(mod),buf)
  ptr=D()
  try:
   f=V();call(d,"cuModuleGetFunction",[P(V),V,S],C.byref(f),mod,b"warp_probe")
   count=257;call(d,"cuMemAlloc_v2",[P(D),Z],C.byref(ptr),count*4)
   params=(V*1)(C.cast(C.byref(ptr),V))
   call(d,"cuLaunchKernel",[V,U,U,U,U,U,U,U,V,P(V),P(V)],f,count,1,1,32,1,1,0,None,params,None)
   call(d,"cuCtxSynchronize",[])
   out=(U*count)()
   call(d,"cuMemcpyDtoH_v2",[V,D,Z],out,ptr,count*4)
   assert list(out)==[528+i for i in range(count)],list(out)[:10]
   print(name,"DEVICE_PASS",count,"values",out[0],out[-1],flush=True)
  finally:
   if ptr.value:call(d,"cuMemFree_v2",[D],ptr)
   call(d,"cuModuleUnload",[V],mod)
finally:call(d,"cuCtxDestroy_v2",[V],ctx)
print("NVRTC_SM70_DIAGNOSTIC_COMPLETE",flush=True)
