"""Opt-in exact loop filter owner in the existing adaptive CUDA context."""
import struct,os
from driver import I,CAP
from resource_contract import need
from restoration_wire import is_sgr,is_yuv,taps,sgr_values,SGR_R1_SCALE,SGR_R2_SCALE

class FilterGPU:
    CHUNK=1024
    def __init__(self,owner):
        self.owner=owner;self.d=owner.d;self.w,self.h=owner.geometry
        w,h=self.w,self.h;self.length=w*h*3//2
        need((w,h) in ((192,256),(640,384),(1920,1088)),"filter geometry")
        profile=owner.device_profile
        need("sm70" in profile["capabilities"] and profile["max_threads_per_block"]>=128,"filter capability")
        self.sizes=(self.length,)*3+(w//64*(h//64)+w//16*(h//16),72)
        self.kernels={name:self.d.function("filter_"+name) for name in ("deblock","cdef","wiener_h","wiener_tile","sgr_tile","copy_chroma")}
        budget=CAP-sum(owner.alloc_sizes)-sum(self.sizes)-(owner.source_frame.capacity if owner.source_frame else 0)
        self.chunks={}
        for name,f in self.kernels.items():
            per=self.d.scratch_bound(f,1,128)
            limit=min(self.CHUNK,budget//per) if per else self.CHUNK
            need(limit>0,"filter scratch capacity")
            self.chunks[name]=limit
        self.scratch=max(self.d.scratch_bound(f,self.chunks[name],128) for name,f in self.kernels.items())
        self.calls={};self.launches=0;self.upload_bytes=0;self.download_bytes=0;self.active=False
        flag=os.environ.get("GPU_AV1_EXPERIMENTAL_FILTER_CHAIN","0")
        need(flag in ("0","1"),"filter chain flag")
        self.chain_enabled=flag=="1";self.chain=None;self.publication=None
        self.chain_frames=0;self.reused_uploads=0;self.saved_upload_bytes=0;self.waits=0
    def begin_chain(self,index,raw,geometry,stages):
        try:
            self.check(raw,geometry)
            need(self.chain_enabled and self.chain is None and self.publication is None and self.owner.epoch.active[0]==index and
                 type(stages) is tuple and len(stages)>=2 and
                 stages==tuple(n for n in ("deblock","cdef","restoration") if n in stages),"filter chain admission")
            self.chain=dict(index=index,stages=stages,step=0,raw=raw,pre=None,slots={})
        except BaseException:
            self.owner.failed=True;self.owner.transaction.poison();self.owner.wave.poison();raise
    def finish_chain(self,index,pixels):
        try:
            c=self.chain
            need(c is not None and not self.active and not self.owner.failed and c["index"]==index and
                 c["step"]==len(c["stages"]) and c["raw"] is pixels,"filter chain incomplete")
            self.publication=(index,pixels);self.chain=None;self.chain_frames+=1
        except BaseException:
            self.owner.failed=True;self.owner.transaction.poison();self.owner.wave.poison();raise
    def admit_publication(self,index,pixels):
        try:
            need(self.chain is None,"unfinished filter chain")
            if self.publication is not None:
                need(self.publication[0]==index and self.publication[1] is pixels,"filter publication identity")
        except BaseException:
            self.owner.failed=True;self.owner.transaction.poison();self.owner.wave.poison();raise
    def retire_publication(self):
        self.publication=None
    def retire(self):
        self.chain=None;self.publication=None
    def chain_input(self,data,preferred,excluded=()):
        # Exact object identity, not equal content or a mutable hash cache.
        # Only a codec-admitted chain can reuse a completed buffer.
        c=self.chain
        if c is not None:
            for i,raw in c["slots"].items():
                if raw is data and i not in excluded:
                    self.reused_uploads+=1;self.saved_upload_bytes+=len(data);return i
        i=next(i for i in (preferred,0,1,2) if i not in excluded)
        self.upload(i,data)
        if c is not None:c["slots"][i]=data
        return i
    def chain_output(self,i):
        data=self.output(i)
        if self.chain is not None:self.chain["slots"][i]=data
        return data
    def chain_target(self,*excluded):
        return next(i for i in (2,1,0) if i not in excluded)

    def allocate(self):self.ps=self.d.reserve(list(self.sizes))
    def check(self,raw,geometry):
        o=self.owner
        need(self.publication is None and not self.active and not o.closed and not o.failed and o.transaction.state=="ready" and o.wave.state=="ready" and o.epoch.active is not None,"filter execution state")
        need(geometry==(self.w,self.h) and type(raw) is bytes and len(raw)==self.length,"filter frame")
    def upload(self,i,data):
        need(len(data)<=self.sizes[i],"filter upload capacity")
        self.d.upload(self.ps[i],data);self.upload_bytes+=len(data)
    def run(self,name,count,args,pixels=False):
        # Bound scratch per launch; each synchronous chunk completes before
        # a later axis/stripe or buffer reuse.
        width=128 if pixels else 1
        chunk=self.chunks[name]*width
        for first in range(0,count,chunk):
            blocks=(min(count-first,chunk)+width-1)//width
            self.d.invoke(self.kernels[name],blocks,128,[*args,I(first)],self.owner.stream)
            self.launches+=1
            if self.chain is None:self.wait()
    def wait(self):
        self.d.record(self.owner.done,self.owner.stream);self.d.event_sync(self.owner.done);self.waits+=1
    def output(self,i):
        if self.chain is not None:self.wait()
        data=self.d.download(self.ps[i],self.length);need(len(data)==self.length,"filter output length")
        self.download_bytes+=len(data);return data
    def perform(self,name,raw,geometry,fn):
        o=self.owner
        try:
            self.check(raw,geometry);self.active=True
            c=self.chain
            if c is not None:
                need(c["index"]==o.epoch.active[0] and c["step"]<len(c["stages"]) and
                     c["stages"][c["step"]]==name and c["raw"] is raw,"filter chain stage/input identity")
                if name=="cdef":c["pre"]=raw
            result=fn();self.calls[name]=self.calls.get(name,0)+1
            if c is not None:
                c["raw"]=result;c["step"]+=1
            return result
        except BaseException:
            o.failed=True;o.transaction.poison();o.wave.poison();raise
        finally:self.active=False
    def deblock(self,raw,geometry,splits,level,chroma,sharpness,tx_splits=None,tx_grid=None):
        def run():
            w,h=geometry;count=w//64*(h//64)
            need(all(type(v) is int for v in (level,chroma,sharpness)) and 0<=level<=63 and 0<=chroma<=63 and 0<=sharpness<=7 and (level or not chroma),"deblock parameters")
            flags=[False]*count if splits is None else splits
            need(len(flags)==count and all(type(v) is bool for v in flags),"deblock flags")
            if tx_splits is not None:
                need(tx_grid is None and len(tx_splits)==count and all(type(v) is bool for v in tx_splits) and not any(a and b for a,b in zip(flags,tx_splits)),"TX flags")
                flags=[1 if a else 2 if b else 0 for a,b in zip(flags,tx_splits)]
            grid=b""
            if tx_grid is not None:
                cols=w//16;rows=h//16
                need(len(tx_grid)==cols*rows and all(type(v) is int and v in (16,32,64) for v in tx_grid),"TX grid")
                for y in range(rows):
                    for x in range(cols):
                        n=tx_grid[y*cols+x];k=n//16
                        need(n!=64 or not flags[(y//4)*(w//64)+x//4],"TX prediction cover")
                        need(all(tx_grid[j*cols+i]==n for j in range(y//k*k,y//k*k+k) for i in range(x//k*k,x//k*k+k)),"TX dyadic cover")
                grid=bytes(tx_grid)
            if not level:return raw
            self.upload(0,raw);self.upload(3,bytes(flags)+grid)
            for vertical in (1,0):
                for p in range(3):
                    if p and not chroma:continue
                    scale=2 if p else 1;pw,ph=w//scale,h//scale;n=16 if not p and grid else 32//scale
                    samples=(pw//n-1)*ph if vertical else (ph//n-1)*pw
                    self.run("deblock",samples,[self.ps[0],self.ps[3],I(int(bool(grid))),I(w),I(h),I(p),I(vertical),I(level),I(chroma),I(sharpness)],True)
            return self.chain_output(0)
        return self.perform("deblock",raw,geometry,run)
    def cdef(self,raw,geometry,skip,params):
        def run():
            from cdef import validate
            v=validate(raw,geometry,skip,params)
            if not any(v[1:]):return raw
            w,h=geometry;src=self.chain_input(raw,0);dst=self.chain_target(src)
            self.upload(3,bytes(skip))
            self.run("cdef",w*h//64,[self.ps[src],self.ps[dst],self.ps[3],I(w),I(h),*(I(x) for x in v)])
            return self.chain_output(dst)
        return self.perform("cdef",raw,geometry,run)
    def restoration(self,raw,geometry,tap,pre_cdef=None):
        def run():
            from restoration import validate
            validate(raw,geometry,tap);w,h=geometry
            if type(tap) is not int:
                validate(pre_cdef,geometry,tap)
                if self.chain is not None:
                    c=self.chain
                    need(pre_cdef is (c["pre"] if c["pre"] is not None else raw),"filter chain pre-CDEF identity")
            src=self.chain_input(raw,0)
            if type(tap) is int:
                dst=self.chain_target(src)
                self.run("wiener_h",self.length,[self.ps[src],self.ps[dst],I(w),I(h),I(tap)],True)
            else:
                pre=src if self.chain is not None and pre_cdef is raw else self.chain_input(pre_cdef,1,(src,))
                if self.chain is not None and pre==src:
                    self.reused_uploads+=1;self.saved_upload_bytes+=self.length
                dst=self.chain_target(src,pre)
                ptrs=[self.ps[i] for i in (src,pre,dst)]
                if is_sgr(tap):
                    ep,x0,x1=sgr_values(tap);s2,s1=SGR_R2_SCALE[ep],SGR_R1_SCALE[ep];q0=x0 if s2 else 0;q1=128-q0-x1 if s1 else 0
                    start=0
                    while start<h:
                        end=min(h,start+64 if start else 56)
                        self.run("sgr_tile",w//8*((end-start+7)//8),[*ptrs,I(w),I(h),I(start),I(end),I(s2),I(s1),I(q0),I(q1)])
                        start=end
                else:
                    coeff=tap if is_yuv(tap) else taps(tap)[0]+taps(tap)[1]
                    self.upload(4,struct.pack("<"+"i"*len(coeff),*coeff))
                    for p in range(3 if is_yuv(tap) else 1):
                        s=2 if p else 1;pw,ph=w//s,h//s;start=0
                        while start<ph:
                            end=min(ph,start+64//s if start else 56//s)
                            self.run("wiener_tile",pw//16*((end-start+7)//8),[*ptrs,self.ps[4],I(w),I(h),I(p),I(start),I(end)])
                            start=end
                if not is_yuv(tap):self.run("copy_chroma",w*h//2,[self.ps[src],self.ps[dst],I(w),I(h)],True)
            return self.chain_output(dst)
        return self.perform("restoration",raw,geometry,run)
    def report(self):
        return dict(calls=self.calls,launches=self.launches,upload_bytes=self.upload_bytes,download_bytes=self.download_bytes,bytes=sum(self.sizes),scratch=self.scratch,chunk_blocks=self.chunks,chain_enabled=self.chain_enabled,chain_frames=self.chain_frames,reused_uploads=self.reused_uploads,saved_upload_bytes=self.saved_upload_bytes,stage_waits=self.waits,chain_active=self.chain is not None,publication_pending=self.publication is not None)
