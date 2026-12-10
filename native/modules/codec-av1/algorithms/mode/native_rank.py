"""Exact native batch binding for the bounded B03 cheap-score policy."""
import ctypes as C
from pathlib import Path
from regional_mode import need
class NativeRank:
    def __init__(self,path):
        self.lib=C.CDLL(str(Path(path).resolve()))
        self.f=self.lib.r5_mode_rank
        u8=C.POINTER(C.c_uint8);i32=C.POINTER(C.c_int32);u32=C.POINTER(C.c_uint32)
        self.f.argtypes=[C.c_uint,C.c_uint,C.c_uint,u8,C.c_size_t,u8,C.c_size_t,i32,C.c_size_t,u32,C.c_size_t,u32,C.c_size_t]
        self.f.restype=C.c_int
    def rank(self,size,source,predictions,pool,k):
        need(size in (32,64) and k in (2,4,8,16) and 1<=len(pool)<=16 and len(predictions)==len(pool),"batch bounds")
        extent=size*size*3//2
        need(len(source)==extent and all(len(p)==extent for p in predictions),"batch extent")
        n=len(pool);m=min(n,k)
        a=(C.c_uint8*extent).from_buffer_copy(source)
        b=(C.c_uint8*(extent*n)).from_buffer_copy(b"".join(predictions))
        v=(C.c_int32*(2*n))(*(x for p in pool for x in p))
        s=(C.c_uint32*n)();idx=(C.c_uint32*m)()
        need(self.f(size,n,k,a,extent,b,extent*n,v,2*n,s,n,idx,m)==m,"native reject")
        return tuple(pool[i] for i in idx),dict(zip(pool,s))
