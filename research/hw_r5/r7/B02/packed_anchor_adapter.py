"""Opt-in research adapter for the existing persistent Anchor call path.
Preserves all baseline validation, candidate ordering and coefficient output.
Owns immutable packed plans for the admitted Q and sizes; no implicit fallback.
"""
import ctypes as C
from contextlib import contextmanager
from pathlib import Path
import hashlib
from unittest.mock import patch
from backend import I,L,P
from persistent_anchor import Anchor

class PackedAnchor(Anchor):
    def __init__(self,native,ac,library,expected_sha256):
        path=Path(library).resolve()
        if hashlib.sha256(path.read_bytes()).hexdigest()!=expected_sha256:
            raise ValueError("packed library identity")
        if native.projection_suffix!="_avx2" or native.qindex not in range(128,241,16):
            raise ValueError("packed strategy scope")
        super().__init__(native,ac)
        self.packed_lib=C.CDLL(str(path))
        self.create=self.packed_lib.r6_anchor_plan_create
        self.create.argtypes=[I,I,P,C.POINTER(L)];self.create.restype=C.c_void_p
        self.destroy=self.packed_lib.r6_anchor_plan_destroy
        self.destroy.argtypes=[C.c_void_p];self.destroy.restype=None
        self.run=self.packed_lib.r6_anchor_inter
        self.run.argtypes=[C.c_void_p,I,I,C.c_void_p,C.c_void_p,P,I,P,C.POINTER(L),C.c_void_p,P]
        self.run.restype=I
        self.plans={};self.closed=False
        try:
            for n,(_,basis,norm,_,_,_) in self.tables.items():
                plan=self.create(n,self.q,basis,norm)
                if not plan:raise RuntimeError("packed plan admission")
                self.plans[n]=plan
        except BaseException:
            self.close();raise
        self.inter=self.packed_inter
        self.stats["packed_inter_calls"]=0
    def packed_inter(self,n,src,pred,pairs,count,basis,norm,choice,error,rec,out):
        if self.closed or self.native.qindex!=self.q:return 1
        result=self.run(self.plans[n],n,self.q,src,pred,pairs,count,choice,error,rec,out)
        if result==0:self.stats["packed_inter_calls"]+=1
        return result
    def __call__(self,*args):
        if self.closed:raise RuntimeError("packed anchor closed")
        return super().__call__(*args)
    def close(self):
        if self.busy:raise RuntimeError("packed anchor busy")
        if not self.closed:
            for plan in self.plans.values():self.destroy(plan)
            self.plans.clear();self.closed=True
    def finish(self):
        stats=super().finish()
        if stats["packed_inter_calls"]!=stats["inter_calls"]:
            raise RuntimeError("packed inter accounting")
        return stats

@contextmanager
def packed_scope(native,ac,library,expected_sha256):
    a=PackedAnchor(native,ac,library,expected_sha256)
    try:
        with patch.object(native,"adaptive_anchor",a):yield a
    finally:
        a.close()
