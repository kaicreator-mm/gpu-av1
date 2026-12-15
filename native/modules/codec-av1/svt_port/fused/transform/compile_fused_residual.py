import ctypes as C,hashlib,pathlib
p=pathlib.Path.cwd();n=C.CDLL('libnvrtc.so.12');prog=C.c_void_p()
n.nvrtcCreateProgram.argtypes=[C.POINTER(C.c_void_p),C.c_char_p,C.c_char_p,C.c_int,C.POINTER(C.c_char_p),C.POINTER(C.c_char_p)]
files=['residual_cta.hpp','fused_residual.hpp','fused_coeff.hpp','rdoq_generated.hpp','square_dct_generated.hpp']
names=(C.c_char_p*len(files))(*(x.encode() for x in files))
headers=(C.c_char_p*len(files))(*((p/x).read_bytes() for x in files))
assert n.nvrtcCreateProgram(C.byref(prog),(p/'fused_residual.cu').read_bytes(),b'fused_residual.cu',len(files),headers,names)==0
opts=(C.c_char_p*2)(b'--gpu-architecture=compute_70',b'--std=c++14')
rc=n.nvrtcCompileProgram(prog,2,opts);size=C.c_size_t();n.nvrtcGetProgramLogSize(prog,C.byref(size));log=C.create_string_buffer(size.value);n.nvrtcGetProgramLog(prog,log);print(log.value.decode(),flush=True);assert rc==0,rc
assert n.nvrtcGetPTXSize(prog,C.byref(size))==0;buf=C.create_string_buffer(size.value);assert n.nvrtcGetPTX(prog,buf)==0
(p/'fused_residual.ptx').write_bytes(buf.raw);print('FUSED_RESIDUAL_SM70_PASS',size.value,hashlib.sha256(buf.raw).hexdigest(),flush=True)
assert n.nvrtcDestroyProgram(C.byref(prog))==0
