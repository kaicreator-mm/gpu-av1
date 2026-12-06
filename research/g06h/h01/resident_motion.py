"""One context and reusable buffers for actual codec motion search.
Only a completed search returns bytes; any failure poisons the session.
The caller must hold the encoded stream until successful context teardown.
"""
import ctypes as C
import time,os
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
        self.codec_epoch=None;self.resident_pair=None;self.reference_uploads=0;self.source_uploads=0;self.consumed_pairs=0
        t=time.perf_counter()
        try:
            self.d=Device(cubin);d=self.d
            flag=os.environ.get("GPU_AV1_EXPERIMENTAL_MOTION_WARP","0")
            if flag not in ("0","1"):raise ValueError("motion warp flag")
            self.warp_motion=flag=="1";suffix="_warp" if self.warp_motion else ""
            if self.warp_motion:
                profile=d.hardware_profile
                if "sm70" not in profile["capabilities"] or profile["max_threads_per_block"]<128 or profile.get("warp_size")!=32:raise RuntimeError("motion warp capability")
            self.reduce_block=32 if self.warp_motion else 1
            self.stream=d.stream();self.score=d.function(("coarse32" if radius==32 else "score")+suffix);self.reduce=d.function(("coarse_reduce32" if radius==32 else "reduce")+suffix)
            self.fine=d.function("fine32"+suffix) if radius==32 else None
            self.scratch=max(d.scratch_bound(self.score,self.grid,128),d.scratch_bound(self.reduce,self.sb,self.reduce_block))
            if self.fine:self.scratch=max(self.scratch,d.scratch_bound(self.fine,self.sb,128))
            d.guard_scratch(self.scratch,sum(self.sizes))
            self.ps=d.reserve(self.sizes);self.events=[d.event() for _ in range(3)]
        except BaseException as primary:
            self.failed=True
            self.close(primary)
            raise
        self.open_ms=(time.perf_counter()-t)*1000
    def begin_codec_frame(self,index,key,reference):
        from resource_contract import FrameEpoch,need
        try:
            need(not self.closed and not self.failed and self.resident_pair is None and not getattr(self,"pending",False),"motion frame state")
            if self.codec_epoch is None:
                self.codec_epoch=FrameEpoch(self.frame_bytes,8 if self.geometry==(640,384) else 4)
            self.codec_epoch.begin(index,key,reference)
        except BaseException:self.failed=True;raise

    def publish_codec_frame(self,index,pixels):
        from resource_contract import need
        try:
            need(not self.closed and not self.failed and self.codec_epoch is not None and self.codec_epoch.active is not None
                 and self.codec_epoch.active[0]==index and not getattr(self,"pending",False),"motion publication state")
            active=self.codec_epoch.active
            need((active[1]<0 and self.resident_pair is None) or self.resident_pair==active,"motion reference pair not consumed")
            self.codec_epoch.publish(index,pixels)
            if self.resident_pair is not None:self.consumed_pairs+=1
            self.resident_pair=None
            # Old prediction data must not survive a new reference publication.
            if hasattr(self,"predictions"):self.predictions=None
        except BaseException:self.failed=True;raise

    def require_resident_pair(self):
        from resource_contract import need
        if self.codec_epoch is not None:
            need(not self.failed and not self.closed and self.resident_pair is not None
                 and self.resident_pair==self.codec_epoch.active,"stale resident motion pair")

    def __call__(self,raw,ref,geometry):
        if self.closed or self.failed:raise RuntimeError("motion session unavailable")
        try:
            if geometry!=self.geometry or type(raw) is not bytes or type(ref) is not bytes or len(raw)!=self.frame_bytes or len(ref)!=self.frame_bytes or len(self.metrics)>=self.max_batches:
                raise ValueError("motion session input or batch bound")
            if self.codec_epoch is not None:
                from hashlib import sha256
                active=self.codec_epoch.active
                if active is None or active[1]<0 or self.resident_pair is not None or sha256(ref).digest()!=self.codec_epoch.reference_digest:
                    raise RuntimeError("motion stale or duplicate reference epoch")
            d=self.d;ps=self.ps;e=self.events;t=time.perf_counter()
            d.upload(ps[0],raw);self.source_uploads+=1
            d.upload(ps[1],ref);self.reference_uploads+=1
            upload=(time.perf_counter()-t)*1000;u=time.perf_counter()
            d.record(e[0],self.stream)
            d.invoke(self.score,self.grid,128,[ps[0],ps[1],ps[2],I(self.w),I(self.h),I(self.radius)],self.stream)
            d.record(e[1],self.stream)
            d.invoke(self.reduce,self.sb,self.reduce_block,[ps[2],ps[3],I(self.radius)],self.stream)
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
            if self.codec_epoch is not None:self.resident_pair=self.codec_epoch.active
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
        if self.codec_epoch is not None and (self.codec_epoch.active is not None or self.resident_pair is not None):
            errors.append("incomplete motion frame epoch")
        if primary is not None:
            # Preserve structured constructor failure if Device already cleaned itself.
            if d is None and hasattr(primary,"failure_receipt"):raise primary
            raise failure_receipt(primary,"resident_motion",errors,quarantined=d is not None and not d.context_destroyed)
        if errors or self.failed:raise RuntimeError("motion session failed: "+repr(errors))
        return dict(motion_variant="warp" if self.warp_motion else "reference",open_ms=self.open_ms,close_ms=(time.perf_counter()-t)*1000,
            batches=self.metrics,device_bytes=sum(self.sizes),scratch_bytes=self.scratch,
            device_plus_scratch=sum(self.sizes)+self.scratch,pinned_bytes=0,
            launches=d.launches,context_destroyed=d.context_destroyed,cleanup_errors=errors,
            reference_residency=dict(managed=self.codec_epoch is not None,
                epoch=self.codec_epoch.report() if self.codec_epoch else None,
                source_uploads=self.source_uploads,reference_uploads=self.reference_uploads,
                consumed_pairs=self.consumed_pairs,active=self.resident_pair,
                retired=d.context_destroyed))
