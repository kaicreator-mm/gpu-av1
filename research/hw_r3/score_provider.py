"""Opt-in reference codec adapter for native persistent asynchronous waves."""
import ctypes as C
import os
from candidate_frontier import validate_wave
import ac_wire as ac
from test_native_data import Coeff

class Group(C.Structure):
    _fields_=[("count",C.c_uint32),("qindex",C.c_uint32),("source",C.c_void_p),("prediction",C.c_void_p),("pixels",C.c_size_t),("coeff",Coeff*2)]
class Result(C.Structure):
    _fields_=[("error",C.c_int32),("pixels",C.c_uint32),("sse",C.c_uint64),("recon",C.c_uint8*4096)]
class Stats(C.Structure):
    _fields_=[(x,C.c_uint64) for x in ("waves","groups","candidates","input_payload_bytes","result_payload_bytes","early_groups","reordered_waves")]+[("peak_in_flight",C.c_uint32)]
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
class Provider:
    def __init__(self,lib,algorithm,cpus):
        self.lib=C.CDLL(str(lib));self.handle=C.c_void_p();ptr=C.c_void_p
        self.lib.gav1_score_create.argtypes=[C.c_char_p,C.POINTER(C.c_int),C.c_size_t,C.POINTER(ptr)]
        self.lib.gav1_score_submit.argtypes=[ptr,C.POINTER(Group),C.c_size_t,C.POINTER(C.c_uint64)]
        self.lib.gav1_score_consume.argtypes=[ptr,C.c_uint64,C.c_size_t,C.POINTER(Result),C.c_size_t]
        self.lib.gav1_score_get_stats.argtypes=[ptr,C.POINTER(Stats)]
        self.lib.gav1_score_destroy.argtypes=[ptr];self.lib.gav1_score_destroy.restype=None
        original=os.sched_getaffinity(0)
        try:
            os.sched_setaffinity(0,set(cpus))
            need(self.lib.gav1_score_create(os.fsencode(algorithm),(C.c_int*len(cpus))(*cpus),len(cpus),C.byref(self.handle))==0,"pool create")
        finally:os.sched_setaffinity(0,original)
        self.pending=None;self.index=0;self.root=0;self.child=0;self.legacy_operand_bytes=0;self.ticket_checks=0;self.cross_waves=0;self.max_groups=0
    def attach(self,native):
        native.frontier_enabled=True;native.child_waves_enabled=True
        native.submit_score_wave=self.submit;native.consume_score_wave=self.consume
    def submit(self,requests):
        validate_wave(requests,ac.scan_for,ac.validate_coeff)
        return self._submit(requests,False)
    def submit_cross(self,waves):
        # The caller presents independently valid fixed-root waves.
        # Only distinct SBs from one published inter reference are admitted.
        need(type(waves) is tuple and 1<=len(waves)<=4 and all(type(w) is tuple and w for w in waves),"cross SB bound")
        roots=set();first=waves[0][0]
        for w in waves:
            validate_wave(w,ac.scan_for,ac.validate_coeff)
            r=w[0]
            need(r.frame>0 and r.frame==first.frame and r.reference_epoch==first.reference_epoch==first.frame-1 and r.qindex==first.qindex and r.trial==(64,(0,0)) and r.x%2==r.y%2==0 and not any(x.child for x in w),"cross fixed root identity")
            need((r.x,r.y) not in roots and all(x.size==(32 if x.plane else 64) for x in w),"distinct SB/root size")
            roots.add((r.x,r.y))
        return self._submit(tuple(r for w in waves for r in w),True)
    def _submit(self,requests,cross):
        need(self.pending is None,"unretired wave")
        self.max_groups=max(self.max_groups,len(requests))
        groups=(Group*len(requests))();retained=[]
        for i,r in enumerate(requests):
            g=groups[i];g.count=len(r.vectors);g.qindex=r.qindex;g.pixels=r.size*r.size
            src=C.c_char_p(r.src);pred=C.c_char_p(r.pred);retained.extend((src,pred))
            g.source=C.cast(src,C.c_void_p);g.prediction=C.cast(pred,C.c_void_p)
            scan=ac.scan_for(r.size)
            for j,v in enumerate(r.vectors):
                c=g.coeff[j];c.tx_size=r.size;c.scan[:]=[v[x] for x in scan];c.eob=max(k+1 for k,x in enumerate(c.scan) if x)
            self.legacy_operand_bytes+=len(r.vectors)*(2*g.pixels+36)
        ticket=C.c_uint64()
        need(self.lib.gav1_score_submit(self.handle,groups,len(groups),C.byref(ticket))==0,"native submit")
        # Verify rejected double submission without perturbing admitted work.
        if self.ticket_checks==0:
            dummy=C.c_uint64(77)
            need(self.lib.gav1_score_submit(self.handle,groups,len(groups),C.byref(dummy))==1 and dummy.value==77,"double submission")
            bad=(Result*2)();need(self.lib.gav1_score_consume(self.handle,ticket.value+1,0,bad,2)==1,"stale ticket")
            self.ticket_checks=2
        self.pending=(ticket.value,requests);self.index=0
        if cross:self.cross_waves+=1
        elif requests[0].child:self.child+=1
        else:self.root+=1
        return ticket.value
    def consume(self,ticket,request):
        need(self.pending is not None and ticket==self.pending[0] and request==self.pending[1][self.index],"ordered identity")
        out=(Result*2)();need(self.lib.gav1_score_consume(self.handle,ticket,self.index,out,2)==0,"native consume")
        result=[]
        for r in out[:len(request.vectors)]:
            if r.error:
                axis,v=divmod(r.error-1,64*4096);vec,rem=divmod(v,4096);stage,op=divmod(rem-1,128);op,comp=divmod(op,2)
                result.append(dict(ordinal=request.ordinal,status="NONCONFORMING_ARITHMETIC",axis=("row","column")[axis],vector=vec,stage=stage,operation=op,component=comp))
            else:
                need(r.pixels==request.size**2 and r.sse<=r.pixels*65025,"result domain")
                result.append(dict(ordinal=request.ordinal,status="OK",sse=r.sse,recon=list(r.recon[:r.pixels])))
        self.index+=1
        if self.index==len(self.pending[1]):self.pending=None
        return result
    def report(self):
        need(self.pending is None,"wave not retired")
        s=Stats();need(self.lib.gav1_score_get_stats(self.handle,C.byref(s))==0,"pool stats")
        d={x:getattr(s,x) for x,_ in Stats._fields_}
        need(d["waves"]==self.root+self.child+self.cross_waves,"wave counts")
        return dict(d,root_waves=self.root,child_waves=self.child,per_candidate_operand_bytes=self.legacy_operand_bytes,ticket_rejects=self.ticket_checks,cross_waves=self.cross_waves,max_groups=self.max_groups)
    def close(self):
        if self.handle:self.lib.gav1_score_destroy(self.handle);self.handle=C.c_void_p()
