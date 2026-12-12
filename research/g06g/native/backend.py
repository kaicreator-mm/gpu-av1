"""G01/G02 explicit research CPU backend; no silent fallback or global patch."""
import ctypes as C
import os
import sys
from pathlib import Path
from functools import lru_cache
import ac_wire as ac
from inverse_scalar import DC,AC
import dc_wire as dc
import inverse_cli as abi

I=C.c_int32
L=C.c_int64
P=C.POINTER(I)
def require(ok,message):
    if not ok:raise RuntimeError(message)

class NativeCPU:
    def __init__(self,library,geometry=(192,256),max_frames=4,qindex=128,hardware_mode=None,*,lane_cpu=None):
        require(type(max_frames) is int and max_frames in (4,8),"native frame bound")
        self.max_frames=max_frames
        require(geometry in ((192,256),(640,384),(1920,1088)),"native geometry")
        self.geometry=geometry
        self.blocks_per_frame=geometry[0]//64*(geometry[1]//64)*3
        # Existing E01 OpenMP affinity contract; bounded research invocation only.
        affinity=os.sched_getaffinity(0)
        workers=os.environ.get("GPU_AV1_CPU_WORKERS","1")
        require(workers in ("1","2","3"),"CPU worker count")
        if lane_cpu is None:
            require(affinity=={0} or (workers!="1" and 0 in affinity and
                    os.environ.get("OMP_NUM_THREADS")=="1" and os.environ.get("OMP_PROC_BIND")=="false"),
                    "native research CPU affinity requires CPU0 or explicit single-threaded worker mode")
        else:
            require(type(lane_cpu) is int and lane_cpu>=0 and affinity=={lane_cpu} and
                    workers=="1" and os.environ.get("OMP_NUM_THREADS")=="1",
                    "native diagnostic lane affinity")
        self.lib=C.CDLL(str(Path(library).resolve()))
        from hwcompute import BYTE_SSE,PROJECT_AC,discover_cpu,select
        mode=hardware_mode if hardware_mode is not None else os.environ.get("GPU_AV1_HW_MODE","reference")
        self.hw_profile=discover_cpu(self.lib)
        self.hw_variant,self.hw_reason=select(BYTE_SSE,self.hw_profile,mode)
        self.hw_mode=mode;self.hw_sse_calls=0
        self.hw_sse_ns=0
        self.hw_measure=os.environ.get("GPU_AV1_PROFILE_STAGES","0")=="1"
        self._byte_sse=getattr(self.lib,self.hw_variant.symbol)
        self._byte_sse.argtypes=[I,C.c_void_p,C.c_void_p,C.POINTER(L)]
        self._byte_sse.restype=C.c_int
        self.inverse=self.lib.inverse_native
        self.inverse.argtypes=[C.c_void_p,C.c_void_p,C.c_uint,C.c_int];self.inverse.restype=C.c_int
        if lane_cpu is not None:
            fn=self.lib.inverse_native_on_cpu
            fn.argtypes=[C.c_void_p,C.c_void_p,C.c_uint,C.c_int];fn.restype=C.c_int
            def inverse(a,b,count,threads):
                require(threads==1 and os.sched_getaffinity(0)=={lane_cpu},"native diagnostic execution affinity")
                return fn(a,b,count,lane_cpu)
            self.inverse=inverse
        self.choose=self.lib.choose_dc
        self.choose.argtypes=[I,P,I,P,P];self.choose.restype=C.c_int
        projection=os.environ.get("GPU_AV1_CPU_PROJECTION","reference")
        require(projection in ("reference","avx2"),"projection strategy")
        self.hw_projection_variant,self.hw_projection_reason=select(PROJECT_AC,self.hw_profile,projection)
        self.projection_suffix="_avx2" if projection=="avx2" else ""
        self.project=getattr(self.lib,self.hw_projection_variant.symbol)
        self.project.argtypes=[I,P,P,P,C.POINTER(L),P];self.project.restype=C.c_int
        self.error=self.lib.block_sse
        self.error.argtypes=[I,P,P,C.POINTER(L)];self.error.restype=C.c_int
        self.inter_choose=self.lib.choose_inter
        self.inter_choose.argtypes=[I,P,P,P,I,P,C.POINTER(L)];self.inter_choose.restype=C.c_int
        self.set_quantizer(qindex)
        self.input=C.create_string_buffer(2*abi.IN*4)
        self.output=C.create_string_buffer(2*abi.OUT*4)
        self.calls={"native_batches":0,"native_ac":0,"dc":0,"projections":0}
    def score_worker(self,cpu):
        """Only the exact score operations, independent mutable buffers."""
        require(os.sched_getaffinity(0)=={cpu} and cpu in self.hw_profile.affinity,"worker affinity")
        # No shared mutable quantizer tables/counters or ctypes bindings;
        # only the loaded code is shared.
        w=object.__new__(NativeCPU)
        for k in ("geometry","blocks_per_frame","max_frames","qindex","hw_measure"):
            setattr(w,k,getattr(self,k))
        w.lib=C.CDLL(self.lib._name)
        w._byte_sse=getattr(w.lib,self.hw_variant.symbol)
        w._byte_sse.argtypes=[I,C.c_void_p,C.c_void_p,C.POINTER(L)];w._byte_sse.restype=C.c_int
        from hwcompute import discover_cpu
        profile=discover_cpu(w.lib)
        require(set(self.hw_variant.requires)<=set(profile.isa),"worker ISA")
        fn=w.lib.inverse_native_on_cpu
        fn.argtypes=[C.c_void_p,C.c_void_p,C.c_uint,C.c_int];fn.restype=C.c_int
        def inverse(a,b,count,threads):
            require(threads==1 and os.sched_getaffinity(0)=={cpu},"worker execution affinity")
            return fn(a,b,count,cpu)
        w.inverse=inverse
        w.input=C.create_string_buffer(2*abi.IN*4);w.output=C.create_string_buffer(2*abi.OUT*4)
        w.calls={"native_batches":0,"native_ac":0,"dc":0,"projections":0}
        w.hw_sse_calls=0;w.hw_sse_ns=0
        return w

    @staticmethod
    @lru_cache(maxsize=8)
    def _quant_tables(qindex):
        levels={n:[(q,dc.dc(q,n,qindex)) for q in range(-1023,1024)] for n in (32,64)}
        packed={n:(I*2047)(*[r for q,r in levels[n]]) for n in (32,64)}
        basis={}
        for n in (32,64):
            b=[ac.inverse_basis(n,p,qindex) for p in ac.SCAN[1:]]
            basis[n]=((I*(15*n*n))(*(v for x in b for v in x)),(L*15)(*(sum(v*v for v in x) for x in b)))
        return levels,packed,basis
    def set_quantizer(self,qindex):
        require(type(qindex) is int and qindex in range(128,241,16),"qctx3 quantizer")
        self.qindex=qindex
        self.small_tables=None
        self.rd_lambda=ac.RD_LAMBDA*(AC[qindex]/AC[128])**2
        levels,self.levels,self.basis=self._quant_tables(qindex)
        self.inter_levels={}
        for n,rows in levels.items():
            best={}
            for q,r in rows:
                if r not in best or (abs(q),q)<(abs(best[r]),best[r]):best[r]=q
            self.inter_levels[n]=sorted(best.items())
    @staticmethod
    @lru_cache(maxsize=8)
    def _small_quant_tables(qindex):
        levels=(I*2047)(*(dc.dc(q,16,qindex) for q in range(-1023,1024)))
        b=[ac.inverse_basis(16,p,qindex) for p in ac.scan_for(16)[1:]]
        basis=((I*(15*256))(*(v for x in b for v in x)),(L*15)(*(sum(v*v for v in x) for x in b)))
        return levels,basis
    def _small(self):
        if self.small_tables is None:self.small_tables=self._small_quant_tables(self.qindex)
        return self.small_tables
    def _descriptor(self,b):
        require(type(b) is dict and set(b)=={"size","qindex","ordinal","coeff","prediction"},"descriptor fields")
        n=b["size"];o=b["ordinal"]
        require(type(n) is int and n in (16,32,64) and type(b["qindex"]) is int and b["qindex"]==self.qindex
            and type(o) is int and 0<=o<self.max_frames*self.blocks_per_frame,"descriptor profile")
        require(type(b["coeff"]) is list,"coefficient list");ac.validate_coeff(b["coeff"],n)
        require(type(b["prediction"]) is list and len(b["prediction"])==n*n
            and all(type(x) is int and 0<=x<=255 for x in b["prediction"]),"prediction domain")
    @staticmethod
    @lru_cache(maxsize=512)
    def _dc_lut(r):
        return bytes(dc.clip(x+r,0,255) for x in range(256))
    def _dc(self,b):
        n=b["size"];q=b["coeff"][0];p=b["prediction"]
        r=dc.dc(q,n,self.qindex);d=dc.clip((-1 if q<0 else 1)*((abs(q*DC[self.qindex])&0xffffff)//(4 if n==64 else 2 if n==32 else 1)),-32768,32767)
        self.calls["dc"]+=1
        return dict(status="OK",ordinal=b["ordinal"],dequant=[d]+[0]*(min(n,32)**2-1),
                    residual=[r]*(n*n),recon=list(bytes(p).translate(self._dc_lut(r))))
    def candidates(self,descriptors):
        require(type(descriptors) is list and 1<=len(descriptors)<=2,"candidate batch bound")
        for b in descriptors:self._descriptor(b)
        # Unique per-call ticket even for the two candidates of one logical TXB.
        out=[None]*len(descriptors);native=[];mapping=[]
        for i,b in enumerate(descriptors):
            if not any(b["coeff"][1:]):out[i]=self._dc(b)
            else:
                native.append(dict(b,ordinal=i));mapping.append(i)
        if native:
            packed=abi.packed(native);require(len(packed)==len(native)*abi.IN*4,"input ABI")
            C.memmove(self.input,packed,len(packed))
            C.memset(self.output,0,C.sizeof(self.output))
            require(self.inverse(self.input,self.output,len(native),1)==0,"native dispatch failed")
            values=abi.project(native,self.output.raw[:len(native)*abi.OUT*4])
            require(len(values)==len(native),"result length")
            for ticket,v in zip(mapping,values):
                require(v["ordinal"]==ticket and v["status"] in ("OK","NONCONFORMING_ARITHMETIC"),"result identity/status")
                out[ticket]=dict(v,ordinal=descriptors[ticket]["ordinal"])
            self.calls["native_batches"]+=1;self.calls["native_ac"]+=len(native)
        require(all(x is not None for x in out),"missing result")
        return out
    def inverse_batch(self,index,descriptors):
        require(type(index) is int and 1<=index<=3 and len(descriptors)==self.blocks_per_frame,"inter batch")
        for i,b in enumerate(descriptors):
            self._descriptor(b)
            require(b["ordinal"]==index*self.blocks_per_frame+i and b["size"]==(64 if i%3==0 else 32)
                and not any(b["coeff"][1:]),"DC inter identity/profile")
        return [self._dc(b) for b in descriptors]
    def select_dc(self,n,samples,pred):
        out=I()
        require(n in (16,32,64) and len(samples)==n*n and type(pred) is int and 0<=pred<=255,"DC shape")
        require(self.choose(n,(I*len(samples))(*samples),pred,self._small()[0] if n==16 else self.levels[n],C.byref(out))==0,"DC search failed")
        return out.value
    def project_coeff(self,n,samples,recon,dc_q):
        require(n in (16,32,64) and len(samples)==len(recon)==n*n,"projection shape")
        b,norm=self._small()[1] if n==16 else self.basis[n];out=(I*15)()
        require(self.project(n,(I*len(samples))(*samples),(I*len(recon))(*recon),b,norm,out)==0,"projection failed")
        coeff=[0]*min(n,32)**2;coeff[0]=dc_q
        for pos,q in zip(ac.scan_for(n)[1:],out):coeff[pos]=q
        self.calls["projections"]+=1
        return coeff
    def sse(self,n,samples,recon):
        require(n in (16,32,64) and len(samples)==len(recon)==n*n,"SSE shape")
        out=L()
        require(self.error(n,(I*len(samples))(*samples),(I*len(recon))(*recon),C.byref(out))==0,"SSE failed")
        return out.value

    def inter_table(self,n):
        if n in self.inter_levels:return self.inter_levels[n]
        require(n==16,"inter transform size")
        best={}
        for q,r in zip(range(-1023,1024),self._small()[0]):
            if r not in best or (abs(q),q)<(abs(best[r]),best[r]):best[r]=q
        self.inter_levels[n]=sorted(best.items())
        return self.inter_levels[n]

    def inter_score(self,n,src,pred,candidates):
        require(n in (16,32,64) and len(src)==len(pred)==n*n,"inter score shape")
        pairs=sorted(candidates)
        require(1<=len(pairs)<=6 and all(type(q) is int and -1023<=q<=1023
            and type(r) is int and r==dc.dc(q,n,self.qindex) for r,q in pairs),"inter candidate domain")
        choice=I(-1);error=L()
        require(self.inter_choose(n,(I*len(src))(*src),(I*len(pred))(*pred),
            (I*(2*len(pairs)))(*(v for pair in pairs for v in pair)),len(pairs),
            C.byref(choice),C.byref(error))==0,"inter score failure")
        require(0<=choice.value<len(pairs),"inter score result identity")
        r,q=pairs[choice.value]
        return (error.value,abs(q),q,r)

    def inter_anchor(self,n,src,pred,candidates):
        require(n in (16,32,64) and len(src)==len(pred)==n*n,"inter anchor shape")
        pairs=sorted(candidates)
        require(1<=len(pairs)<=6 and all(type(q) is int and -1023<=q<=1023
            and type(r) is int and r==dc.dc(q,n,self.qindex) for r,q in pairs),"inter anchor candidate domain")
        fn=getattr(self,"_inter_anchor",None)
        if fn is None:
            fn=getattr(self.lib,"inter_anchor"+self.projection_suffix)
            fn.argtypes=[I,C.c_void_p,C.c_void_p,P,I,P,C.POINTER(L),P,C.POINTER(L),C.c_void_p,P]
            fn.restype=C.c_int;self._inter_anchor=fn
        a=bytes(src);b=bytes(pred);rec=C.create_string_buffer(n*n)
        choice=I(-1);error=L();out=(I*15)();basis,norm=self._small()[1] if n==16 else self.basis[n]
        require(fn(n,a,b,(I*(2*len(pairs)))(*(v for pair in pairs for v in pair)),len(pairs),
            basis,norm,C.byref(choice),C.byref(error),rec,out)==0,"inter anchor failure")
        require(0<=choice.value<len(pairs),"inter anchor result identity")
        q=pairs[choice.value][1];coeff=[0]*min(n,32)**2;coeff[0]=q
        for pos,value in zip(ac.scan_for(n)[1:],out):coeff[pos]=value
        ac.validate_coeff(coeff,n)
        return error.value,q,list(rec.raw),coeff

    def adaptive_anchor(self,n,src,pred,candidates,ordinal):
        require(type(n) is int and n in (16,32,64) and len(src)==n*n,"anchor shape")
        require(type(ordinal) is int and 0<=ordinal<self.max_frames*self.blocks_per_frame,"anchor ordinal")
        if type(pred) is int:
            require(0<=pred<=255 and candidates is None,"intra anchor profile")
            fn=getattr(self,"_intra_anchor",None)
            if fn is None:
                fn=getattr(self.lib,"intra_anchor"+self.projection_suffix)
                fn.argtypes=[I,C.c_void_p,I,P,P,C.POINTER(L),P,C.POINTER(L),C.c_void_p,P]
                fn.restype=C.c_int;self._intra_anchor=fn
            levels=self._small()[0] if n==16 else self.levels[n]
            basis,norm=self._small()[1] if n==16 else self.basis[n]
            q=I();err=L();rec=C.create_string_buffer(n*n);out=(I*15)()
            require(fn(n,bytes(src),pred,levels,basis,norm,C.byref(q),C.byref(err),rec,out)==0,"intra anchor failure")
            require(-1023<=q.value<=1023 and 0<=err.value<=n*n*65025,"intra anchor result")
            full=[0]*min(n,32)**2;full[0]=q.value
            for pos,v in zip(ac.scan_for(n)[1:],out):full[pos]=v
            ac.validate_coeff(full,n)
            result=err.value,q.value,list(rec.raw),full
        else:
            require(candidates is not None,"inter anchor candidates")
            result=self.inter_anchor(n,src,pred,candidates)
            require(0<=result[0]<=n*n*65025,"inter anchor result")
        self.calls["dc"]+=1;self.calls["projections"]+=1
        return result

    def sparse_recon(self,n,src,pred,vectors,ordinal):
        require(type(n) is int and n in (32,64) and len(src)==len(pred)==n*n,"sparse shape")
        require(type(ordinal) is int and 0<=ordinal<self.max_frames*self.blocks_per_frame,"sparse ordinal")
        require(type(vectors) is list and 1<=len(vectors)<=2,"sparse group")
        for v in vectors:
            ac.validate_coeff(v)
            require(any(v[p] for p in ac.SCAN[1:]),"sparse mixed only")
        fn=getattr(self,"_sparse_recon",None)
        if fn is None:
            fn=self.lib.sparse_recon_q
            fn.argtypes=[I,I,C.c_void_p,C.c_void_p,P,I,P,C.POINTER(L),C.c_void_p]
            fn.restype=C.c_int;self._sparse_recon=fn
        count=len(vectors);status=(I*count)();errors=(L*count)()
        pixels=C.create_string_buffer(count*n*n)
        coeff=(I*(16*count))(*(v[p] for v in vectors for p in ac.SCAN))
        require(fn(n,self.qindex,bytes(src),bytes(pred),coeff,count,status,errors,pixels)==0,"sparse inverse dispatch")
        out=[]
        for i,e in enumerate(status):
            if e:
                axis,v=divmod(e-1,64*4096);vec,rem=divmod(v,4096)
                stage,op=divmod(rem-1,128);op,comp=divmod(op,2)
                require(e>0 and axis in (0,1) and 0<=vec<n and 2<=stage<=31 and errors[i]==-1,"sparse failure location")
                out.append(dict(ordinal=ordinal,status="NONCONFORMING_ARITHMETIC",axis=("row","column")[axis],
                    vector=vec,stage=stage,operation=op,component=comp))
            else:
                require(0<=errors[i]<=n*n*65025,"sparse SSE")
                out.append(dict(ordinal=ordinal,status="OK",recon=list(pixels.raw[i*n*n:(i+1)*n*n]),sse=errors[i]))
        return out

    def byte_sse(self,n,src,pred):
        require(n in (16,32,64) and len(src)==len(pred)==n*n,"byte SSE shape")
        result=L()
        if self.hw_measure:
            from time import perf_counter_ns
            start=perf_counter_ns()
        require(self._byte_sse(n,bytes(src),bytes(pred),C.byref(result))==0 and 0<=result.value<=n*n*65025,"byte SSE result")
        self.hw_sse_calls+=1
        if self.hw_measure:self.hw_sse_ns+=perf_counter_ns()-start
        return result.value

    def hardware_report(self):
        return dict(profile=self.hw_profile.report(),mode=self.hw_mode,
                    variant=self.hw_variant.id,qualification=self.hw_variant.qualification,
                    reason=self.hw_reason,projection_variant=self.hw_projection_variant.id,projection_reason=self.hw_projection_reason,sse_calls=self.hw_sse_calls,
                    sse_host_ns=self.hw_sse_ns if self.hw_measure else None)

    def predict_subpel(self,ref,geometry,p,bx,by,vector,visible_height=None):
        from subpel import plane_params
        import mv_contract as mv
        require(geometry==self.geometry and p in (0,1,2) and type(ref) is bytes
            and len(ref)==geometry[0]*geometry[1]*3//2,"subpel frame")
        require(visible_height is None or (geometry==(1920,1088) and visible_height==1080),"subpel visible geometry")
        require(type(bx) is int and type(by) is int and 0<=bx<geometry[0]//64 and 0<=by<geometry[1]//64
            and mv.legal(vector,bx,by,*geometry,32,half=True),"subpel block/vector")
        off,w,h,x,y,n,dx,dy=plane_params(geometry,p,bx,by,vector,visible_height)
        fn=getattr(self,"_predict_subpel",None)
        if fn is None:
            fn=self.lib.predict_subpel
            fn.argtypes=[C.c_void_p,I,I,I,I,I,I,I,I,C.c_void_p];fn.restype=C.c_int
            self._predict_subpel=fn
        # Retain the immutable full reference for the duration of the call.
        ptr=C.cast(C.c_char_p(ref),C.c_void_p).value
        out=C.create_string_buffer(n*n)
        require(fn(ptr+off,w,h,w,x,y,n,dx,dy,out)==0,"subpel prediction")
        return list(out.raw)

    def partition_search(self,raw,ref,x,y,size,radius):
        from partition_mv import legal
        w,h=self.geometry
        require(type(raw) is bytes and type(ref) is bytes and len(raw)==len(ref)==w*h*3//2,"partition search input")
        require(size in (32,64) and radius in (16,32) and x>=0 and y>=0 and x*32+size<=w and y*32+size<=h,"partition search block")
        fn=getattr(self,"_partition_search",None)
        if fn is None:
            fn=self.lib.partition_search;fn.argtypes=[C.c_void_p,C.c_void_p,I,I,I,I,I,I,P,C.POINTER(L)]
            fn.restype=C.c_int;self._partition_search=fn
        out=(I*2)();err=L()
        require(fn(raw,ref,w,h,x*32,y*32,size,radius,out,C.byref(err))==0,"partition search")
        v=tuple(out)
        require(v!=(0,0) and legal(v,x,y,size,self.geometry,radius) and 0<=err.value<=size*size*3//2*65025,"partition search result")
        return v,err.value
    def deblock(self,raw,geometry,splits,level,chroma,sharpness,tx_splits=None,tx_grid=None):
        # Visible geometry may be native1080 even when inverse uses aligned HD.
        w,h=geometry
        require(geometry==self.geometry or (geometry==(1920,1080) and self.geometry==(1920,1088)),"deblock native geometry")
        require(type(raw) is bytes and len(raw)==w*h*3//2,"deblock frame")
        require(all(type(v) is int for v in (level,chroma,sharpness)) and 0<=level<=63 and 0<=chroma<=63 and 0<=sharpness<=7 and (level or not chroma),"deblock parameters")
        count=(w//64)*((h+63)//64)
        if splits is None:splits=[False]*count
        require(len(splits)==count and all(type(v) is bool for v in splits) and (h%64==0 or not any(splits)),"deblock partition map")
        if tx_splits is not None:
            require(len(tx_splits)==count and all(type(v) is bool for v in tx_splits)
                and not any(a and b for a,b in zip(splits,tx_splits))
                and (h%64==0 or not any(tx_splits)),"deblock transform map")
        if tx_grid is not None:
            require(tx_splits is None and h%64==0 and len(tx_grid)==(w//16)*(h//16)
                and all(type(v) is int and v in (16,32,64) for v in tx_grid),"deblock TX grid")
            # Native validates complete dyadic cover and prediction boundaries
            # even for a no-op level, prior to mutating the output.
            fn=self.lib.deblock420_grid
            fn.argtypes=[C.c_void_p,I,I,I,C.c_void_p,I,I,I,I,C.c_void_p,I];fn.restype=C.c_int
            out=C.create_string_buffer(raw,len(raw))
            require(fn(out,len(raw),w,h,bytes(splits),count,level,chroma,sharpness,bytes(tx_grid),len(tx_grid))==0,"native deblock TX grid")
            return out.raw if level else raw
        if not level:return raw
        fn=self.lib.deblock420 if tx_splits is None else self.lib.deblock420_tx
        flags=bytes(splits) if tx_splits is None else bytes(1 if a else 2 if b else 0 for a,b in zip(splits,tx_splits))
        fn.argtypes=[C.c_void_p,I,I,I,C.c_void_p,I,I,I,I];fn.restype=C.c_int
        out=C.create_string_buffer(raw,len(raw))
        require(fn(out,len(raw),w,h,flags,count,level,chroma,sharpness)==0,"native deblock")
        return out.raw

    def restoration(self,raw,geometry,tap,pre_cdef=None):
        from restoration import validate
        validate(raw,geometry,tap)
        require(geometry==self.geometry,"Wiener native geometry")
        w,h=geometry
        if type(tap) is not int:
            from restoration_wire import taps,is_yuv,is_sgr
            validate(pre_cdef,geometry,tap)
            if is_sgr(tap):
                from restoration_wire import sgr_values
                fn=self.lib.sgr420
                fn.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p,I,I,I,I,I,I];fn.restype=C.c_int
                out=C.create_string_buffer(len(raw))
                require(fn(raw,pre_cdef,out,len(raw),w,h,*sgr_values(tap))==0,"native SGR")
                return out.raw
            fn=self.lib.wiener420_yuv if is_yuv(tap) else self.lib.wiener420_2d
            fn.argtypes=[C.c_void_p,C.c_void_p,C.c_void_p,I,I,I,C.c_void_p];fn.restype=C.c_int
            out=C.create_string_buffer(len(raw));coeff=(I*18)(*tap) if is_yuv(tap) else (I*6)(*(taps(tap)[0]+taps(tap)[1]))
            require(fn(raw,pre_cdef,out,len(raw),w,h,coeff)==0,"native 2D Wiener")
            return out.raw
        fn=self.lib.wiener420_h
        fn.argtypes=[C.c_void_p,C.c_void_p,I,I,I,I];fn.restype=C.c_int
        out=C.create_string_buffer(len(raw))
        require(fn(raw,out,len(raw),w,h,tap)==0,"native Wiener")
        return out.raw

    def cdef(self,raw,geometry,skip,params):
        from cdef import validate
        params=validate(raw,geometry,skip,params)
        require(geometry==self.geometry,"CDEF native geometry")
        if not any(params[1:]):return raw
        w,h=geometry;fn=self.lib.cdef420
        fn.argtypes=[C.c_void_p,C.c_void_p,I,I,I,C.c_void_p,I,I,I,I,I,I];fn.restype=C.c_int
        out=C.create_string_buffer(len(raw))
        require(fn(raw,out,len(raw),w,h,bytes(skip),len(skip),*params)==0,"native CDEF")
        return out.raw

    def predict_partition(self,ref,geometry,p,x,y,size,vector,visible_height=None):
        from subpel import partition_params
        from partition_mv import native_candidate
        require(visible_height is None or (geometry==(1920,1088) and visible_height==1080),"partition visible geometry")
        require(geometry==self.geometry and p in (0,1,2) and type(ref) is bytes
            and len(ref)==geometry[0]*geometry[1]*3//2,"partition subpel frame")
        require(type(x) is int and type(y) is int and size in (32,64)
            and 0<=x*32<=geometry[0]-size and 0<=y*32<=geometry[1]-size
            and native_candidate(vector,x,y,size,geometry,32,visible_height,True),"partition subpel block/vector")
        off,w,h,px,py,n,dx,dy=partition_params(geometry,p,x,y,size,vector,visible_height)
        fn=getattr(self,"_predict_subpel",None)
        if fn is None:
            fn=self.lib.predict_subpel
            fn.argtypes=[C.c_void_p,I,I,I,I,I,I,I,I,C.c_void_p];fn.restype=C.c_int
            self._predict_subpel=fn
        ptr=C.cast(C.c_char_p(ref),C.c_void_p).value
        out=C.create_string_buffer(n*n)
        require(fn(ptr+off,w,h,w,px,py,n,dx,dy,out)==0,"partition subpel prediction")
        return list(out.raw)
