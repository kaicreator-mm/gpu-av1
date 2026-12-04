"""One context and reusable buffers for actual codec motion search.
Only a completed search returns bytes; any failure poisons the session.
The caller must hold the encoded stream until successful context teardown.
"""
import ctypes as C
import time
from driver import Device,I,F,failure_receipt

class ResidentMotion:
    def __init__(self,cubin,geometry,max_batches=3,radius=16):
        if geometry not in ((192,256),(640,384),(1920,1088)):raise ValueError("unsupported codec geometry")
        if type(max_batches) is not int or not 1<=max_batches<=(7 if geometry==(640,384) else 3):raise ValueError("batch bound")
        if radius not in (16,32):raise ValueError("radius")
        self.radius=radius;self.max_batches=max_batches
        self.geometry=geometry;self.w,self.h=geometry
        self.sb=self.w//64*(self.h//64);self.grid=self.sb*289
        self.frame_bytes=self.w*self.h*3//2
        self.sizes=[self.frame_bytes,self.frame_bytes,self.grid*8,self.sb*48]
        self.metrics=[];self.failed=False;self.closed=False;self.d=None
        t=time.perf_counter()
        try:
            self.d=Device(cubin);d=self.d
            self.stream=d.stream();self.score=d.function("coarse32" if radius==32 else "score");self.reduce=d.function("coarse_reduce32" if radius==32 else "reduce")
            self.fine=d.function("fine32") if radius==32 else None
            self.scratch=max(d.scratch_bound(self.score,self.grid,128),d.scratch_bound(self.reduce,self.sb,1))
            if self.fine:self.scratch=max(self.scratch,d.scratch_bound(self.fine,self.sb,128))
            d.guard_scratch(self.scratch,sum(self.sizes))
            self.ps=d.reserve(self.sizes);self.events=[d.event() for _ in range(3)]
        except BaseException as primary:
            self.failed=True
            self.close(primary)
            raise
        self.open_ms=(time.perf_counter()-t)*1000
    def __call__(self,raw,ref,geometry):
        if self.closed or self.failed:raise RuntimeError("motion session unavailable")
        try:
            if geometry!=self.geometry or type(raw) is not bytes or type(ref) is not bytes or len(raw)!=self.frame_bytes or len(ref)!=self.frame_bytes or len(self.metrics)>=self.max_batches:
                raise ValueError("motion session input or batch bound")
            d=self.d;ps=self.ps;e=self.events;t=time.perf_counter()
            d.upload(ps[0],raw);d.upload(ps[1],ref)
            upload=(time.perf_counter()-t)*1000;u=time.perf_counter()
            d.record(e[0],self.stream)
            d.invoke(self.score,self.grid,128,[ps[0],ps[1],ps[2],I(self.w),I(self.h),I(self.radius)],self.stream)
            d.record(e[1],self.stream)
            d.invoke(self.reduce,self.sb,1,[ps[2],ps[3],I(self.radius)],self.stream)
            if self.fine:d.invoke(self.fine,self.sb,128,[ps[0],ps[1],ps[3],I(self.w),I(self.h)],self.stream)
            d.record(e[2],self.stream);d.event_sync(e[2])
            wait=(time.perf_counter()-u)*1000
            values=[]
            for a,b in ((0,1),(1,2)):
                v=F();d.elapsed(C.byref(v),e[a],e[b]);values.append(v.value)
            u=time.perf_counter();out=d.download(ps[3],self.sizes[3]);download=(time.perf_counter()-u)*1000
            if len(out)!=self.sizes[3]:raise RuntimeError("short GPU motion result")
            self.metrics.append(dict(upload_ms=upload,compute_wait_ms=wait,score_ms=values[0],
                reduce_ms=values[1],download_ms=download,wall_ms=(time.perf_counter()-t)*1000))
            return out
        except BaseException:
            self.failed=True
            raise
    def close(self,primary=None):
        # Never hide a primary encode/dispatch/wait error behind cleanup.
        if self.closed:
            if primary is not None:raise primary
            raise RuntimeError("motion session already closed")
        self.closed=True;t=time.perf_counter();errors=[]
        d=self.d
        if d is not None:
            try:errors.extend(d.close())
            except BaseException as exc:errors.append(str(exc))
            if not d.context_destroyed:errors.append("context destruction unconfirmed")
        if primary is not None:
            # Preserve structured constructor failure if Device already cleaned itself.
            if d is None and hasattr(primary,"failure_receipt"):raise primary
            raise failure_receipt(primary,"resident_motion",errors,quarantined=d is not None and not d.context_destroyed)
        if errors or self.failed:raise RuntimeError("motion session failed: "+repr(errors))
        return dict(open_ms=self.open_ms,close_ms=(time.perf_counter()-t)*1000,
            batches=self.metrics,device_bytes=sum(self.sizes),scratch_bytes=self.scratch,
            device_plus_scratch=sum(self.sizes)+self.scratch,pinned_bytes=0,
            launches=d.launches,context_destroyed=d.context_destroyed,cleanup_errors=errors)
