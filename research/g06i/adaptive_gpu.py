"""Resident mixed-size AC inverse for the existing adaptive CPU scheduler.

Only AC inverse/reconstruction is offloaded. DC anchors, coefficient
projection, motion, RD, entropy and filters remain on the CPU.
No speculative prediction, fallback, or per-candidate device allocation.
"""
import time
from driver import Device,U,failure_receipt
import inverse_cli as abi

CAPACITY=2
SIZES=(CAPACITY*abi.IN*4,CAPACITY*abi.OUT*4)

def need(ok,msg):
    if not ok:raise RuntimeError(msg)

class AdaptiveGPU:
    def __init__(self,cubin,native):
        self.native=native;self.d=None;self.failed=False;self.closed=False
        self.metrics=dict(batches=0,ac=0,dc=0,upload_bytes=0,download_bytes=0,
                          wall_ms=0.0,by_size={16:0,32:0,64:0})
        try:
            self.d=Device(cubin);d=self.d
            self.kernel=d.function("inverse_blocks")
            self.stream=d.stream();self.done=d.event()
            self.scratch=d.scratch_bound(self.kernel,CAPACITY,64)
            d.guard_scratch(self.scratch,sum(SIZES))
            self.ps=d.reserve(list(SIZES))
        except BaseException as exc:
            self.failed=True;self.close(exc)

    def __getattr__(self,name):
        return getattr(self.native,name)

    def candidates(self,descriptors):
        need(not self.closed and not self.failed,"adaptive GPU session unavailable")
        try:
            need(type(descriptors) is list and 1<=len(descriptors)<=CAPACITY,"candidate batch bound")
            for b in descriptors:self.native._descriptor(b)
            out=[None]*len(descriptors);ac=[];mapping=[]
            for i,b in enumerate(descriptors):
                if any(b["coeff"][1:]):
                    ac.append(dict(b,ordinal=i));mapping.append(i)
                else:
                    out[i]=self.native._dc(b);self.metrics["dc"]+=1
            if ac:
                d=self.d;t=time.perf_counter()
                raw=abi.packed(ac);count=len(ac);length=count*abi.OUT*4
                need(len(raw)==count*abi.IN*4,"GPU input ABI")
                d.upload(self.ps[0],raw)
                d.memset(self.ps[1],255,length)
                d.invoke(self.kernel,count,64,[*self.ps,U(count)],self.stream)
                d.record(self.done,self.stream);d.event_sync(self.done)
                data=d.download(self.ps[1],length)
                need(len(data)==length,"GPU output ABI")
                values=abi.project(ac,data)
                need(len(values)==count,"GPU candidate count")
                for i,v in zip(mapping,values):
                    need(v["ordinal"]==i and v["status"] in ("OK","NONCONFORMING_ARITHMETIC"),"GPU candidate identity/status")
                    out[i]=dict(v,ordinal=descriptors[i]["ordinal"])
                m=self.metrics;m["batches"]+=1;m["ac"]+=count
                m["upload_bytes"]+=len(raw);m["download_bytes"]+=length
                m["wall_ms"]+=(time.perf_counter()-t)*1000
                for b in ac:m["by_size"][b["size"]]+=1
            need(all(v is not None for v in out),"missing GPU candidate")
            return out
        except BaseException:
            self.failed=True;raise

    def close(self,primary=None):
        if self.closed:
            if primary is not None:raise primary
            raise RuntimeError("adaptive GPU session already closed")
        self.closed=True;d=self.d;errors=[]
        if d is not None:
            try:errors.extend(d.close())
            except BaseException as exc:errors.append(str(exc))
            if not d.context_destroyed:errors.append("context destruction unconfirmed")
        if primary is not None:
            if d is None and hasattr(primary,"failure_receipt"):raise primary
            raise failure_receipt(primary,"adaptive_gpu",errors,quarantined=d is not None and not d.context_destroyed)
        if errors or self.failed:raise RuntimeError("adaptive GPU session failed: "+repr(errors))
        return dict(profile="adaptive-ac-inverse",**self.metrics,device_bytes=sum(SIZES),
                    scratch_bytes=self.scratch,device_plus_scratch=sum(SIZES)+self.scratch,
                    launches=d.launches,context_destroyed=d.context_destroyed,cleanup_errors=errors)
