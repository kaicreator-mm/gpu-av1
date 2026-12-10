"""B01 actual versioned readback is the data consumed by B05.
Conservative host-mediated boundary; no shared CUDA context claim.
"""
import ctypes as C
from pathlib import Path
def handoff(path,source,reference):
    if len(source)!=368640 or len(reference)!=368640:raise ValueError("frame extent")
    lib=C.CDLL(str(Path(path).resolve()));f=lib.r5_reference_handoff
    f.argtypes=[C.c_void_p,C.c_void_p,C.c_size_t,C.c_void_p,C.c_void_p,C.POINTER(C.c_uint64),C.c_size_t];f.restype=C.c_int
    a=C.create_string_buffer(source);b=C.create_string_buffer(reference)
    x=C.create_string_buffer(len(source));y=C.create_string_buffer(len(reference));stats=(C.c_uint64*8)()
    if f(a,b,len(source),x,y,stats,8)!=0 or x.raw!=source or y.raw!=reference:raise RuntimeError("B01 handoff failed")
    return x.raw,y.raw,dict(zip(("uploads","downloads","h2d","d2h","retired","device_bytes","pinned_bytes","context_destroyed"),stats))
