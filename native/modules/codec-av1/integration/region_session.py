"""Explicit optional native B05 plan-session consumer; no implicit fallback."""
import ctypes as C
from pathlib import Path
from threading import get_ident
from stream_output import need


class RegionSession:
    def __init__(self, path):
        from region_graph import RegionGraph, CB
        self._execute = RegionGraph.execute
        self.lib = C.CDLL(str(Path(path).resolve()))
        P,Z,U=C.c_void_p,C.c_size_t,C.c_uint64
        self.open=self.lib.r5_d01_region_open
        self.open.argtypes=[C.POINTER(P)];self.open.restype=C.c_int
        self.run=self.lib.r5_d01_region_run
        self.run.argtypes=[P,P,Z,CB,C.c_uint,C.POINTER(U),Z];self.run.restype=C.c_int
        self.profile_native=getattr(self.lib,'r5_d01_region_profile',None)
        if self.profile_native is not None:
            self.profile_native.argtypes=[P,C.POINTER(U),Z];self.profile_native.restype=C.c_int
        self.close_native=self.lib.r5_d01_region_close
        self.close_native.argtypes=[P,C.POINTER(U),Z];self.close_native.restype=C.c_int
        self.handle=P();self.owner=get_ident();self.calls=0;self.failed=False;self.closed=False

    def _check(self):
        need(get_ident()==self.owner and not self.closed and not self.failed,'region session unavailable')

    def f(self,*args):
        self._check()
        if not self.handle.value:
            need(self.open(C.byref(self.handle))==0 and self.handle.value,'region session open')
        rc=self.run(self.handle,*args)
        if rc:self.failed=True
        else:self.calls+=1
        return rc

    def execute(self,*args,**kwargs):
        self._check()
        try:return self._execute(self,*args,**kwargs)
        except BaseException:
            self.failed=True;raise

    def _close(self):
        need(get_ident()==self.owner,'region session owner')
        need(not self.closed,'region session already closed')
        self.closed=True
        if not self.handle.value:return 0,[0,0,0]
        stats=(C.c_uint64*3)();h=self.handle;self.handle=C.c_void_p()
        rc=self.close_native(h,stats,3)
        return rc,list(stats)

    def finish(self):
        self._check()
        profile=None
        if self.profile_native is not None:
            raw=(C.c_uint64*8)()
            if self.handle.value:
                need(self.profile_native(self.handle,raw,8)==0,'region timing receipt')
            calls,total,admission,build,execute,prepare,rd,commit=raw
            need(calls==self.calls and admission+build+execute<=total and prepare+rd+commit<=execute,
                 'region timing extent')
            profile=dict(calls=calls,total_ns=total,admission_ns=admission,plan_build_ns=build,
                         execute_ns=execute,projection_callback_ns=prepare,rd_callback_ns=rd,commit_callback_ns=commit,
                         executor_other_ns=execute-prepare-rd-commit,
                         scope='host monotonic intervals; callbacks nested in execution; not device kernel timings')
        rc,(hits,misses,entries)=self._close()
        need(rc==0 and hits+misses==self.calls and entries==misses<=8,'region session terminal proof')
        report=dict(calls=self.calls,hits=hits,misses=misses,entries=entries,
                    scope='owning plans only; fresh native executor and proof per call')
        if profile is not None:report['timing']=profile
        return report

    def abort(self):
        if self.closed:return
        rc,_=self._close()
        # Native close destroys the owner on the owning thread even when
        # the session latched a failure. It returns nonzero in that case.
        need(self.failed or rc==0,'region session abort cleanup')
