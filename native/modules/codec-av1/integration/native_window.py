"""Bounded reuse of the existing NativeCPU helper, not reference ownership."""
import os
from threading import get_ident
from time import perf_counter_ns
from stream_output import need

_ENV = ('GPU_AV1_CPU_WORKERS','GPU_AV1_HW_MODE','GPU_AV1_CPU_PROJECTION',
        'GPU_AV1_PROFILE_STAGES','OMP_NUM_THREADS','OMP_PROC_BIND')
_COUNTERS = ('native_batches','native_ac','dc','projections')

class NativeWindow:
    def __init__(self, factory, *, frames, window, geometry, qindex):
        need(type(frames) is int and 1 <= frames <= 36000 and window in (1,2,4), 'native window bounds')
        self.factory=factory; self.frames=frames; self.window=window
        self.geometry=geometry; self.qindex=qindex; self.owner=get_ident()
        self.scope=self._scope(); self.native=None; self.active=None; self.next_index=0
        self.failed=False; self.closed=False; self.created=0; self.reused=0; self.init_ns=0

    @staticmethod
    def _scope():
        return (tuple(sorted(os.sched_getaffinity(0))),tuple(os.environ.get(k) for k in _ENV))

    def _check(self, native):
        need(get_ident()==self.owner and self._scope()==self.scope,'native owner/configuration drift')
        need(native.geometry==self.geometry and native.qindex==self.qindex and native.max_frames==4,
             'native profile drift')
        need(set(native.calls)==set(_COUNTERS) and all(type(v) is int and v>=0 for v in native.calls.values()) and
             type(native.hw_sse_calls) is int and native.hw_sse_calls>=0 and
             type(native.hw_sse_ns) is int and native.hw_sse_ns>=0,'native counter contract')

    def acquire(self,index):
        try:
            need(not self.failed and not self.closed and self.active is None and index==self.next_index<self.frames,
                 'native picture admission')
            need(get_ident()==self.owner and self._scope()==self.scope,'native owner/configuration drift')
            if self.native is None:
                t=perf_counter_ns(); self.native=self.factory(); self.init_ns+=perf_counter_ns()-t
                self.created+=1
            else:
                self.reused+=1
            self._check(self.native)
            # Per-picture diagnostics remain comparable to the cold constructor.
            # Rebind the dict rather than mutate a previously returned ledger.
            self.native.calls={k:0 for k in _COUNTERS}
            self.native.hw_sse_calls=0; self.native.hw_sse_ns=0
            self.active=index
            return self.native
        except BaseException:
            self.abort(); raise

    def complete(self,index,native):
        try:
            need(not self.failed and not self.closed and self.active==index and native is self.native,
                 'native picture completion')
            self._check(native)
            self.active=None; self.next_index+=1
            if self.next_index%self.window==0 or self.next_index==self.frames:
                self.native=None
        except BaseException:
            self.abort(); raise

    def finish(self):
        try:
            need(get_ident()==self.owner and not self.failed and not self.closed and self.active is None and
                 self.native is None and self.next_index==self.frames and self.created+self.reused==self.frames,
                 'native window incomplete')
            self.closed=True
            return dict(window=self.window,pictures=self.next_index,instances=self.created,reuses=self.reused,
                        constructor_ns=self.init_ns,scope='host helper reuse; not CUDA context or normative reference ownership')
        except BaseException:
            self.abort(); raise

    def abort(self):
        if not self.closed:
            self.failed=True; self.closed=True; self.active=None; self.native=None
