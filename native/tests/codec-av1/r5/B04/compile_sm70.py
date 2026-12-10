"""Compile B04 exact source with explicitly provided NVRTC 12.x library."""
import ctypes as C, pathlib, sys
lib, source, inverse, out = sys.argv[1:]
nv = C.CDLL(lib)
P=C.c_void_p; I=C.c_int; Z=C.c_size_t; S=C.c_char_p
def bind(name,args):
    f=getattr(nv,name);f.argtypes=args;f.restype=I;return f
create=bind("nvrtcCreateProgram",[C.POINTER(P),S,S,I,C.POINTER(S),C.POINTER(S)])
compile=bind("nvrtcCompileProgram",[P,I,C.POINTER(S)])
logsize=bind("nvrtcGetProgramLogSize",[P,C.POINTER(Z)])
log=bind("nvrtcGetProgramLog",[P,P])
size=bind("nvrtcGetCUBINSize",[P,C.POINTER(Z)])
get=bind("nvrtcGetCUBIN",[P,P])
destroy=bind("nvrtcDestroyProgram",[C.POINTER(P)])
def ck(rc):
    if rc: raise RuntimeError("NVRTC "+str(rc))
p=P();headers=(S*1)(pathlib.Path(inverse).read_bytes());names=(S*1)(b"inverse.cu")
ck(create(C.byref(p),pathlib.Path(source).read_bytes(),b"b04.cu",1,headers,names))
try:
    opts=(S*2)(b"--gpu-architecture=sm_70",b"--std=c++17")
    rc=compile(p,2,opts);n=Z();ck(logsize(p,C.byref(n)));buf=C.create_string_buffer(n.value);ck(log(p,buf));print(buf.value.decode(),flush=True);ck(rc)
    ck(size(p,C.byref(n)));buf=C.create_string_buffer(n.value);ck(get(p,buf));pathlib.Path(out).write_bytes(buf.raw)
finally: ck(destroy(C.byref(p)))
