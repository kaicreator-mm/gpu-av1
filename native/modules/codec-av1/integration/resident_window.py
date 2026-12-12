"""Explicit bounded SM70 projection session; the codec owns every reference.

The worker owns only the retained CUDA context. All calls are synchronous,
with original Portfolio.prepare/augment/selected and regional graph intact.
"""
import ctypes as C
import os
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256
from threading import get_ident
from stream_output import need

FRAME=368640
COUNTERS=('waves','items','h2d','d2h','launches','proofs','device_bytes','pinned_bytes','scratch_bytes')

class NativeResidentAPI:
    frame_bytes=FRAME
    def __init__(self,path):
        self.lib=C.CDLL(str(path));self.handle=C.c_void_p();P=C.c_void_p;Z=C.c_size_t;U=C.c_uint64
        for name,args in (('open',[C.c_char_p,P,P,Z,C.c_uint,C.POINTER(P)]),('begin',[P,P,P,Z]),
                          ('run',[P,P,P,P,Z]),('end',[P,C.POINTER(U),Z]),('close',[P,C.POINTER(U),Z])):
            f=getattr(self.lib,'r5_d01_resident_window_'+name);f.argtypes=args;f.restype=C.c_int;setattr(self,'_'+name,f)
    def open(self,cubin,src,ref,limit):
        # Bytes remain alive for the whole synchronous native call; the
        # provider uploads before returning and retains no host pointers.
        need(type(src) is bytes and type(ref) is bytes and len(src)==len(ref)==self.frame_bytes,'resident ABI frames')
        a=C.c_char_p(src);b=C.c_char_p(ref)
        return self._open(os.fsencode(cubin),a,b,len(src),limit,C.byref(self.handle))
    def begin(self,src,ref):
        need(type(src) is bytes and type(ref) is bytes and len(src)==len(ref)==self.frame_bytes,'resident ABI frames')
        a=C.c_char_p(src);b=C.c_char_p(ref)
        return self._begin(self.handle,a,b,len(src))
    def run(self,req,desc,out,count):return self._run(self.handle,req,desc,out,count)
    def end(self):
        z=(C.c_uint64*12)();rc=self._end(self.handle,z,12);return rc,list(z)
    def close(self):
        z=(C.c_uint64*12)();rc=self._close(self.handle,z,12);self.handle=C.c_void_p();return rc,list(z)

class ResidentWindow:
    frame_bytes=FRAME
    waves_per_frame=300
    def __init__(self,path,cubin,limit,*,api_factory=NativeResidentAPI):
        need(limit in (2,4),'resident window bound')
        self.api=api_factory(path);self.cubin=cubin;self.limit=limit;self.owner=get_ident()
        self.pool=ThreadPoolExecutor(max_workers=1,thread_name_prefix='d01-resident-owner')
        self.opened=False;self.active=False;self.failed=False;self.closed=False
        self.frames=0;self.ref_reuses=0;self.windows=0;self.current=[]
        self.last_reference=None;self.active_reference=None;self.expected_reuse=0
        self.wave_count=0;self.item_count=0
        self.closed_frames=0;self.h2d=0;self.d2h=0;self.peak_device=0;self.peak_pinned=0
    def _check(self):need(get_ident()==self.owner and not self.failed and not self.closed,'resident window unavailable')
    def _call(self,name,*args):return self.pool.submit(getattr(self.api,name),*args).result()
    def begin(self,src,ref):
        self._check()
        try:
            need(not self.active and type(src) is bytes and type(ref) is bytes and len(src)==len(ref)==self.frame_bytes,'resident frame binding')
            if self.opened:
                need(self.last_reference is not None,'resident prior reference missing')
                rc=self._call('begin',src,ref)
            else:
                need(not self.current,'resident window residue')
                rc=self._call('open',self.cubin,src,ref,self.limit)
                if rc==0:self.opened=True
            need(rc==0,'resident frame upload')
            self.expected_reuse=int(self.last_reference is not None and self.last_reference==ref)
            self.active_reference=ref;self.wave_count=self.item_count=0
            self.active=True;return self
        except BaseException:self.failed=True;raise
    def run(self,handle,req,desc,out,count):
        self._check()
        try:
            need(handle is self and self.opened and self.active and type(count) is int and 1<=count<=48 and self.wave_count<self.waves_per_frame,'resident wave binding')
            rc=self._call('run',req,desc,out,count);need(rc==0,'resident wave execution')
            self.wave_count+=1;self.item_count+=count;return rc
        except BaseException:self.failed=True;raise
    def end(self):
        self._check()
        try:
            need(self.opened and self.active,'resident frame missing')
            rc,z=self._call('end');need(rc==0 and len(z)==12,'resident frame receipt')
            need(all(type(v) is int and v>=0 for v in z),'resident counter domain')
            r=dict(zip(COUNTERS+('frame_complete','reference_reused','window_frames'),z))
            need(r['frame_complete']==1 and r['reference_reused'] in (0,1) and r['window_frames']==len(self.current)+1 and
                 (self.current or r['reference_reused']==0) and r['waves']==self.waves_per_frame and r['launches']==3*self.waves_per_frame and r['proofs']==self.waves_per_frame and
                 self.waves_per_frame<=r['items']<=48*self.waves_per_frame and r['h2d']==(2-r['reference_reused'])*self.frame_bytes+40*r['items'],'resident frame evidence')
            need(r['waves']==self.wave_count and r['items']==self.item_count and r['reference_reused']==self.expected_reuse,'resident observed work drift')
            need(0<r['device_bytes']<=64*1024**2 and 0<r['pinned_bytes']<=8*1024**2 and r['scratch_bytes']<=32*1024**2 and r['scratch_bytes']<=r['device_bytes'] and r['d2h']>0,'resident resource extent')
            self.last_reference=self.active_reference;self.active_reference=None
            self.active=False;self.current.append(r.copy());self.frames+=1;self.ref_reuses+=r['reference_reused']
            if len(self.current)==self.limit:self.flush()
            return r
        except BaseException:self.failed=True;raise
    def flush(self):
        self._check()
        try:
            need(not self.active,'active resident frame')
            if not self.opened:return
            rc,z=self._call('close');self.opened=False
            need(rc==0 and len(z)==12 and z[9]==1 and z[11]==len(self.current) and z[10]==sum(r['reference_reused'] for r in self.current),'resident window close proof')
            for i,k in enumerate(COUNTERS[:6]):need(z[i]==sum(r[k] for r in self.current),'resident window aggregate drift')
            for i,k in enumerate(COUNTERS[6:],6):need(all(r[k]==z[i] for r in self.current),'resident allocation drift')
            self.closed_frames+=z[11];self.h2d+=z[2];self.d2h+=z[3]
            self.peak_device=max(self.peak_device,z[6]);self.peak_pinned=max(self.peak_pinned,z[7])
            self.windows+=1;self.current.clear();self.last_reference=None
        except BaseException:self.failed=True;raise
    def finish(self):
        self._check()
        try:
            self.flush();need(self.closed_frames==self.frames,'resident frame extent')
            self.closed=True;self.pool.shutdown(wait=True)
            return dict(window=self.limit,frames=self.frames,windows=self.windows,reference_reuses=self.ref_reuses,
                        h2d=self.h2d,d2h=self.d2h,context_destroyed=self.windows,
                        peak_device_bytes=self.peak_device,peak_pinned_bytes=self.peak_pinned)
        except BaseException:self.abort();raise
    def abort(self):
        if self.closed:return
        need(get_ident()==self.owner,'resident owner');self.failed=True
        try:
            if self.opened:
                rc,z=self._call('close');self.opened=False
                need(len(z)==12 and z[9]==1,'resident abort destruction proof')
        finally:
            self.last_reference=self.active_reference=None;self.current.clear()
            self.closed=True;self.pool.shutdown(wait=True)
    def portfolio_factory(self,original):
        window=self
        class WindowPortfolio(original):
            # Reuse the accepted Portfolio's prepare/augment/selected. Only
            # its physical transport lifetime changes; no new codec owner.
            def __init__(self,bridge,cubin,q,ap,ac,resident=None,source=None,reference=None):
                need(resident and cubin==window.cubin and q==208,'resident portfolio scope')
                self.resident=True;self.ap=ap;self.ac=ac;self.q=q;self.orig=ap.candidates
                self.current={};self.added={};self.stats=dict(waves=0,ready=0,rejects=0,duplicates=0,sse_rejects=0,added=0,consumed=0)
                self.digest=sha256();self.vectors=None;self.device_stats=None
                self.handle=window.begin(source,reference);self.run=window.run
            def __exit__(self,*args):
                if args[0] is not None:window.abort();return False
                self.device_stats=window.end();need(self.device_stats['waves']==self.stats['waves'] and self.device_stats['items']==self.stats['ready'],'resident portfolio terminal extent')
        return WindowPortfolio
