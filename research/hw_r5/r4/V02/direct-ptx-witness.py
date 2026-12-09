"""Direct PTX SM70 reconstruction clamp qualification, no CUDA C++/NVRTC.
Run under exclusive GPU admission; this is a primitive witness, not an encoder benchmark.
"""
import ctypes as c
import hashlib
import json
import pathlib
import sys

PTX = r"""
.version 6.0
.target sm_70
.address_size 64
.visible .entry recon_clamp(.param .u64 output) {
 .reg .b32 %r<12>;
 .reg .b64 %rd<4>;
 ld.param.u64 %rd1, [output];
 mov.u32 %r1, %ctaid.x;
 mov.u32 %r2, %tid.x;
 mov.u32 %r3, %ntid.x;
 mad.lo.u32 %r4, %r1, %r3, %r2;
 shr.u32 %r5, %r4, 15;
 and.b32 %r6, %r4, 32767;
 sub.s32 %r6, %r6, 16384;
 add.s32 %r7, %r5, %r6;
 max.s32 %r8, %r7, 0;
 min.s32 %r8, %r8, 255;
 cvt.u64.u32 %rd2, %r4;
 add.u64 %rd3, %rd1, %rd2;
 st.global.u8 [%rd3], %r8;
 ret;
}
""".strip()+"\n"
outdir=pathlib.Path(sys.argv[1])
outdir.mkdir(parents=True,exist_ok=True)
(outdir/"recon-clamp.ptx").write_text(PTX)
api=c.CDLL("libcuda.so.1")
I,U,P,D,Z=c.c_int,c.c_uint,c.c_void_p,c.c_uint64,c.c_size_t
PI,PP,PD=c.POINTER(I),c.POINTER(P),c.POINTER(D)
def call(name,types,*args):
    f=getattr(api,name);f.argtypes=types;f.restype=I
    rc=f(*args)
    if rc: raise RuntimeError(f"{name}: {rc}")
call("cuInit",[U],0)
device=I();major=I();minor=I();driver=I()
call("cuDeviceGet",[PI,I],c.byref(device),0)
for attr,value in ((75,major),(76,minor)):
    call("cuDeviceGetAttribute",[PI,I,I],c.byref(value),attr,device)
assert (major.value,minor.value)==(7,0)
call("cuDriverGetVersion",[PI],c.byref(driver))
ctx=P();mod=P();buf=D()
n=256*32768
call("cuCtxCreate_v2",[PP,U,I],c.byref(ctx),0,device)
try:
    # Driver JIT directly consumes the generated PTX string.
    source=c.create_string_buffer(PTX.encode())
    call("cuModuleLoadData",[PP,P],c.byref(mod),c.cast(source,P))
    fn=P()
    call("cuModuleGetFunction",[PP,P,c.c_char_p],c.byref(fn),mod,b"recon_clamp")
    call("cuMemAlloc_v2",[PD,Z],c.byref(buf),n)
    params=(P*1)(c.cast(c.byref(buf),P))
    call("cuLaunchKernel",[P,U,U,U,U,U,U,U,P,PP,PP],fn,n//256,1,1,256,1,1,0,None,params,None)
    call("cuCtxSynchronize",[])
    got=c.create_string_buffer(n)
    call("cuMemcpyDtoH_v2",[P,D,Z],got,buf,n)
    expected=b"".join(b"\0"*(16385-p)+bytes(range(1,255))+b"\xff"*(16129+p) for p in range(256))
    assert len(expected)==n and got.raw==expected,"direct PTX reconstruction mismatch"
    attrs={}
    for name,attr in (("registers_per_thread",4),("local_bytes_per_thread",3),("shared_bytes",1)):
        val=I()
        call("cuFuncGetAttribute",[PI,I,P],c.byref(val),attr,fn)
        attrs[name]=val.value
    result=dict(status="PASS",architecture="sm_70",driver=driver.value,ptx_sha256=hashlib.sha256(PTX.encode()).hexdigest(),output_sha256=hashlib.sha256(got.raw).hexdigest(),exact_pairs=n,attrs=attrs,compiler="driver PTX JIT",cuda_cpp=False,nvrtc=False)
finally:
    try:
        if buf.value: call("cuMemFree_v2",[D],buf)
    finally:
        try:
            if mod.value: call("cuModuleUnload",[P],mod)
        finally: call("cuCtxDestroy_v2",[P],ctx)
(outdir/"direct-ptx.json").write_text(json.dumps(result,indent=2)+"\n")
print(json.dumps(result))
