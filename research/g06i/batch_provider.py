"""Frame-independent candidate analysis on resident CUDA, ordered CPU entropy.
Batches 32 SB, no speculative reference generation or context-dependent RD.
"""
import struct,ctypes as C,time,os
from resident_motion import ResidentMotion
from driver import I,F,D
import mv_contract as mv
import ac_wire as ac
import inter_wire as inter
RS=4172
CHUNK=32
PRED_STRIDE=4096
def pack_vectors(candidates,geometry,radius,half):
    w,h=geometry;cols=w//64;sb=cols*(h//64)
    need(len(candidates)==sb,"motion candidate count")
    values=[]
    for i,c in enumerate(candidates):
        need(len(c)==2 and c[0]==mv.ZERO and c[1]!=mv.ZERO and mv.legal(c[1],i%cols,i//cols,w,h,radius,half),"motion candidate domain")
        values.extend(c[1])
    return struct.pack("<"+"i"*len(values),*values)
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
class BatchMotion(ResidentMotion):
    def __init__(self,cubin,geometry,native,max_batches,radius=16,half=False):
        super().__init__(cubin,geometry,max_batches,radius)
        self.pending=False;self.residual_metrics=[];self.qindex=native.qindex
        self.half=half;self.predictions=None;self.prediction_kernel=None
        try:
            d=self.d;self.propose=d.function("propose");self.reconstruct=d.function("reconstruct")
            self.lanes=6*min(CHUNK,self.sb)
            # NativeCPU constructs and validates the exact accepted basis.
            tables=[]
            for n in (64,32):
                rows=native.inter_levels[n]
                need(1<=len(rows)<=2047 and rows==sorted(rows),"DC table")
                tables.extend([len(rows)]+[v for pair in rows for v in pair]+[0]*(4094-2*len(rows)))
            t=struct.pack("<8190i",*tables)
            b=b"".join(bytes(native.basis[n][0]) for n in (64,32))
            norm=b"".join(bytes(native.basis[n][1]) for n in (64,32))
            sizes=[len(t),len(b),len(norm),self.lanes*3*RS]
            flag=os.environ.get("GPU_AV1_EXPERIMENTAL_PRED_SMALL","0")
            need(flag in ("0","1") and (flag=="0" or half),"small prediction requires half")
            self.small_prediction=flag=="1"
            if half:
                if self.small_prediction:
                    profile=d.hardware_profile
                    need("sm70" in profile["capabilities"] and profile["max_threads_per_block"]>=128,"small prediction capability")
                self.prediction_kernel=d.function("predict_fractional_small" if self.small_prediction else "predict_fractional")
                sizes.extend([self.sb*8,self.lanes*PRED_STRIDE])
            scratch=max(d.scratch_bound(self.propose,self.lanes,128),
                        d.scratch_bound(self.reconstruct,2*self.lanes,64),self.scratch)
            if self.prediction_kernel is not None:
                scratch=max(scratch,d.scratch_bound(self.prediction_kernel,self.lanes,128))
            d.guard_scratch(scratch,sum(sizes))
            self.extra=d.reserve(sizes);self.sizes.extend(sizes);self.scratch=scratch
            for p,data in zip(self.extra,(t,b,norm)):d.upload(p,data)
        except BaseException as primary:
            self.failed=True;self.close(primary)
    def __call__(self,raw,ref,geometry):
        need(not self.pending,"previous residual batch unconsumed")
        self.predictions=None
        data=super().__call__(raw,ref,geometry)
        self.pending=True
        return data
    def prepare(self,candidates,visible_height=None):
        need(self.pending and not self.failed and not self.closed,"residual without completed motion")
        try:
            self.require_resident_pair()
            packed=pack_vectors(candidates,self.geometry,self.radius,self.half)
            need(visible_height is None or (self.geometry==(1920,1088) and visible_height==1080),"visible prediction geometry")
            d=self.d;e=self.events;raw=[];samples=[];predictions=[]
            if self.half:d.upload(self.extra[4],packed)
            prediction=self.extra[5] if self.half else D(0)
            start=time.perf_counter()
            for first in range(0,self.sb,CHUNK):
                lanes=6*min(CHUNK,self.sb-first);out=self.extra[3]
                d.memset(out,0,lanes*3*RS)
                if self.half:
                    d.memset(prediction,0,lanes*PRED_STRIDE)
                    d.record(e[0],self.stream)
                    d.invoke(self.prediction_kernel,lanes,128,[self.ps[1],self.extra[4],prediction,I(self.w),I(self.h),I(visible_height or self.h),I(first)],self.stream)
                    d.record(e[1],self.stream);d.event_sync(e[1])
                    ptime=F();d.elapsed(C.byref(ptime),e[0],e[1])
                d.record(e[0],self.stream)
                d.invoke(self.propose,lanes,128,[self.ps[0],self.ps[1],self.ps[3],*self.extra[:3],out,I(self.w),I(self.h),I(first),prediction],self.stream)
                d.record(e[1],self.stream)
                d.invoke(self.reconstruct,lanes*2,64,[self.ps[0],self.ps[1],self.ps[3],out,I(self.w),I(self.h),I(first),I(self.qindex),prediction],self.stream)
                d.record(e[2],self.stream);d.event_sync(e[2])
                times=[]
                for a,b in ((0,1),(1,2)):
                    v=F();d.elapsed(C.byref(v),e[a],e[b]);times.append(v.value)
                t=time.perf_counter();data=d.download(out,lanes*3*RS)
                samples.append(dict(first=first,lanes=lanes,propose_ms=times[0],inverse_ms=times[1],
                    download_ms=(time.perf_counter()-t)*1000,bytes=len(data)))
                raw.append(data)
                if self.half:
                    t=time.perf_counter();pred=d.download(prediction,lanes*PRED_STRIDE)
                    need(len(pred)==lanes*PRED_STRIDE,"fractional prediction output")
                    predictions.append(pred)
                    samples[-1].update(prediction_ms=ptime.value,prediction_download_ms=(time.perf_counter()-t)*1000)
            data=b"".join(raw);need(len(data)==self.sb*6*3*RS,"batch output shape")
            self.residual_metrics.append(dict(wall_ms=(time.perf_counter()-start)*1000,chunks=samples))
            self.predictions=b"".join(predictions) if self.half else None
            self.pending=False
            return data
        except BaseException:
            self.failed=True;raise
    def prediction(self,sb,mode,p,n):
        self.require_resident_pair()
        need(self.half and self.predictions is not None and 0<=sb<self.sb and mode in (0,1)
             and p in (0,1,2) and n==(64 if p==0 else 32),"fractional prediction identity")
        off=(sb*6+mode*3+p)*PRED_STRIDE
        pred=self.predictions[off:off+n*n]
        need(len(pred)==n*n,"fractional prediction length")
        return pred
    @staticmethod
    def zero_error(data,sb,mode,p,n):
        off=(sb*6+mode*3+p)*3*RS
        anchor=struct.unpack_from("<i",data,off+4)[0]
        z=struct.unpack_from("<i",data,off+4168)[0]
        need(0<=anchor<=z<=n*n*65025,"zero residual SSE domain")
        return z
    @staticmethod
    def plane(data,sb,mode,p,n):
        first=(sb*6+mode*3+p)*3*RS
        records=[]
        for k in range(3):
            off=first+k*RS;state,sse,*values=struct.unpack_from("<18i",data,off)
            v=[0]*1024
            for pos,q in zip(ac.SCAN,values):v[pos]=q
            ac.validate_coeff(v)
            if k==0:need(state==0 and not any(values[1:]),"anchor state")
            else:
                need(v[0]==records[0][0][0],"DC identity")
                if k==1:need(not any(values[5:]),"short shape")
                duplicate=(v==records[0][0] or v==records[1][0]) if k==2 else v==records[0][0]
                need((state==-1)==duplicate,"dedup identity")
            if state==0:
                need(0<=sse<=n*n*65025,"residual SSE")
                rec=data[off+72:off+72+n*n];need(len(rec)==n*n,"reconstruction length")
                records.append((v,sse,rec))
            else:
                if state!=-1:
                    axis,z=divmod(state-1,64*4096);vec,rem=divmod(z,4096);stage=(rem-1)//128
                    need(state>0 and axis in (0,1) and vec<n and 2<=stage<=31,"arithmetic failure location")
                records.append((v,None,None))
        return records
    def close(self,primary=None):
        if primary is None and self.pending:
            primary=RuntimeError("unconsumed residual batch")
        result=super().close(primary)
        result["residual"]=self.residual_metrics
        result["prediction_variant"]="small" if self.small_prediction else "reference"
        return result
