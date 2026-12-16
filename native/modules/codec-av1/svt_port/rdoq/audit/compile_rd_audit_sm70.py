import ctypes as C,hashlib,pathlib
p=pathlib.Path.cwd()
n=C.CDLL('libnvrtc.so.12');prog=C.c_void_p()
n.nvrtcCreateProgram.argtypes=[C.POINTER(C.c_void_p),C.c_char_p,C.c_char_p,C.c_int,C.POINTER(C.c_char_p),C.POINTER(C.c_char_p)]
header=(p/'rdoq_audit.hpp').read_bytes()
heads=(C.c_char_p*1)(header);names=(C.c_char_p*1)(b'rdoq_audit.hpp')
assert n.nvrtcCreateProgram(C.byref(prog),(p/'rdoq_audit_batch.cu').read_bytes(),b'rdoq_audit_batch.cu',1,heads,names)==0
opts=(C.c_char_p*2)(b'--gpu-architecture=compute_70',b'--std=c++14')
rc=n.nvrtcCompileProgram(prog,2,opts);size=C.c_size_t();n.nvrtcGetProgramLogSize(prog,C.byref(size));log=C.create_string_buffer(size.value);n.nvrtcGetProgramLog(prog,log);print(log.value.decode(),flush=True);assert rc==0,rc
assert n.nvrtcGetPTXSize(prog,C.byref(size))==0;buf=C.create_string_buffer(size.value);assert n.nvrtcGetPTX(prog,buf)==0
(p/'rdoq_audit_batch.ptx').write_bytes(buf.raw);print('RDOQ_SM70_PTX_PASS',size.value,hashlib.sha256(buf.raw).hexdigest(),flush=True)
assert n.nvrtcDestroyProgram(C.byref(prog))==0
