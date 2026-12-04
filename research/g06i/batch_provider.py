"""Frame-independent candidate analysis on resident CUDA, ordered CPU entropy.
Batches 32 SB, no speculative reference generation or context-dependent RD.
"""
import struct,ctypes as C,time
from resident_motion import ResidentMotion
from driver import I,F
import ac_wire as ac
import inter_wire as inter
RS=4172
CHUNK=32
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
class BatchMotion(ResidentMotion):
    def __init__(self,cubin,geometry,native,max_batches,radius=16):
        super().__init__(cubin,geometry,max_batches,radius)
        self.pending=False;self.residual_metrics=[];self.qindex=native.qindex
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
            scratch=max(d.scratch_bound(self.propose,self.lanes,128),
                        d.scratch_bound(self.reconstruct,2*self.lanes,64),self.scratch)
            d.guard_scratch(scratch,sum(sizes))
            self.extra=d.reserve(sizes);self.sizes.extend(sizes);self.scratch=scratch
            for p,data in zip(self.extra,(t,b,norm)):d.upload(p,data)
        except BaseException as primary:
            self.failed=True;self.close(primary)
    def __call__(self,raw,ref,geometry):
        need(not self.pending,"previous residual batch unconsumed")
        data=super().__call__(raw,ref,geometry)
        self.pending=True
        return data
    def prepare(self,candidates):
        need(self.pending and not self.failed and not self.closed,"residual without completed motion")
        try:
            need(len(candidates)==self.sb and all(len(c)==2 for c in candidates),"two motion candidates required")
            d=self.d;e=self.events;raw=[];samples=[]
            start=time.perf_counter()
            for first in range(0,self.sb,CHUNK):
                lanes=6*min(CHUNK,self.sb-first);out=self.extra[3]
                d.memset(out,0,lanes*3*RS)
                d.record(e[0],self.stream)
                d.invoke(self.propose,lanes,128,[self.ps[0],self.ps[1],self.ps[3],*self.extra[:3],out,I(self.w),I(self.h),I(first)],self.stream)
                d.record(e[1],self.stream)
                d.invoke(self.reconstruct,lanes*2,64,[self.ps[0],self.ps[1],self.ps[3],out,I(self.w),I(self.h),I(first),I(self.qindex)],self.stream)
                d.record(e[2],self.stream);d.event_sync(e[2])
                times=[]
                for a,b in ((0,1),(1,2)):
                    v=F();d.elapsed(C.byref(v),e[a],e[b]);times.append(v.value)
                t=time.perf_counter();data=d.download(out,lanes*3*RS)
                samples.append(dict(first=first,lanes=lanes,propose_ms=times[0],inverse_ms=times[1],
                    download_ms=(time.perf_counter()-t)*1000,bytes=len(data)))
                raw.append(data)
            data=b"".join(raw);need(len(data)==self.sb*6*3*RS,"batch output shape")
            self.residual_metrics.append(dict(wall_ms=(time.perf_counter()-start)*1000,chunks=samples))
            self.pending=False
            return data
        except BaseException:
            self.failed=True;raise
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
        return result
