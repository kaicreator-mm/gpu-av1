"""Ordered whole-frame filter boundary for the bounded R5 codec profile.
Provider owns physical execution and completion; the existing FrameEpoch
owns reference identity. No implicit fallback or new reference store.
"""
from hashlib import sha256
from resource_contract import FrameEpoch

ORDER=("deblock","cdef","restoration")
def require(ok,why):
    if not ok:raise ValueError(why)
def digest(data):return sha256(data).hexdigest()

class FilterBoundary:
    def __init__(self,native,stages,device=None):
        require(stages in ((),ORDER),"only admitted fixed profile or explicit omission")
        require(native.geometry==(640,384),"bounded aligned geometry")
        if device is not None:
            require(device.native is native and device.filters is not None and device.filters.chain_enabled and stages==ORDER,"explicit fixed device chain")
        self.native=native
        self.device=device
        self.stages=stages
        self.epoch=device.epoch if device else FrameEpoch(368640,native.max_frames)
        self.active=None
        self.failed=False
        self.records=[]
    def __getattr__(self,name):return getattr(self.native,name)
    def begin_frame(self,index,key,reference):
        require(not self.failed and self.active is None,"frame boundary")
        try:
            (self.device.begin_frame if self.device else self.epoch.begin)(index,key,reference)
            self.active=dict(index=index,key=key,reference_sha256=digest(reference) if reference is not None else None,chain=[],pixels=None,finished=False)
        except Exception:
            self.failed=True
            raise
    def begin_filter_chain(self,index,raw,geometry,stages):
        try:
            require(not self.failed and self.active is not None and index==self.active["index"],"active frame identity")
            require(stages==self.stages==ORDER and self.active["pixels"] is None,"fixed chain identity")
            require(type(raw) is bytes and len(raw)==368640 and geometry==self.native.geometry,"whole-frame halo")
            if self.device:require(self.device.begin_filter_chain(index,raw,geometry,stages),"device chain admission")
            self.active["pixels"]=raw
            return True
        except Exception:
            self.failed=True
            raise
    def apply(self,name,raw,geometry,*args):
        try:
            a=self.active
            require(not self.failed and a is not None and not a["finished"],"inactive filter")
            require(len(a["chain"])<len(self.stages) and self.stages[len(a["chain"])]==name,"stage order")
            require(a["pixels"] is raw and geometry==self.native.geometry,"stage input identity")
            result=getattr(self.device or self.native,name)(raw,geometry,*args)
            require(type(result) is bytes and len(result)==368640,"whole-frame output")
            a["chain"].append(dict(stage=name,input_sha256=digest(raw),output_sha256=digest(result)))
            a["pixels"]=result
            return result
        except Exception:
            self.failed=True
            raise
    def deblock(self,*args):return self.apply("deblock",*args)
    def cdef(self,*args):return self.apply("cdef",*args)
    def restoration(self,*args):return self.apply("restoration",*args)
    def finish_filter_chain(self,index,pixels):
        try:
            a=self.active
            require(not self.failed and a is not None and a["index"]==index and a["pixels"] is pixels and len(a["chain"])==3,"complete chain")
            if self.device:self.device.finish_filter_chain(index,pixels)
            a["finished"]=True
        except Exception:
            self.failed=True
            raise
    def publish_frame(self,index,pixels):
        try:
            a=self.active
            require(not self.failed and a is not None and a["index"]==index,"publish frame identity")
            require(type(pixels) is bytes and len(pixels)==368640,"publish extent")
            require(not self.stages or (a["finished"] and a["pixels"] is pixels),"publish completed filter only")
            (self.device.publish_frame if self.device else self.epoch.publish)(index,pixels)
            self.records.append(dict(index=index,key=a["key"],reference_sha256=a["reference_sha256"],chain=a["chain"],filtered_sha256=digest(pixels),omitted=[] if self.stages else list(ORDER)))
            self.active=None
        except Exception:
            self.failed=True
            raise
