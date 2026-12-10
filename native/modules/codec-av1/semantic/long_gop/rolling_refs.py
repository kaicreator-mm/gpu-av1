"""C02 bounded closed GOP, single-reference picture selection.

Extend the existing codec slot owner. No second DPB, no device ownership,
no compound, hidden pictures or hierarchical prediction.
"""
from dataclasses import dataclass
from hashlib import sha256
from inter_wire import ReferenceChain,inter_header,prior

def need(ok,why):
    if not ok:raise ValueError(why)

@dataclass(frozen=True)
class Plan:
    index:int
    generation:int
    key:bool
    selected_slot:int|None
    selected_index:int|None
    refresh_slot:int|None
    reference:bytes|None
    reason:str
    scores:tuple

class RollingReferences(ReferenceChain):
    def __init__(self,geometry=(640,384),max_gop=12,slots=3):
        need(geometry==(640,384) and 2<=max_gop<=12 and slots==3,"bounded profile")
        super().__init__(geometry)
        self.max_gop=max_gop;self.live_slots=slots
        self.last_key=-1;self.active=None;self.failed=False
    def begin(self,index,source,previous,future=None,cut=False,diagnostic_oldest=False):
        try:
            need(not self.failed and self.active is None and index==self.next_index,"ordered picture admission")
            need(type(source) is bytes and len(source)==self.frame_bytes,"whole source picture")
            need(previous is None if index==0 else type(previous) is bytes and len(previous)==self.frame_bytes,"previous source identity")
            need(future is None or type(future) is bytes and len(future)==self.frame_bytes,"bounded lookahead")
            def sad(a,b):
                return sum(abs(x-y) for x,y in zip(a[:245760:32],b[:245760:32]))
            auto=bool(previous is not None and sad(source,previous)>32*7680 and (future is None or sad(source,future)<sad(source,previous)))
            key=index==0 or cut or auto or index-self.last_key>=self.max_gop
            reason="initial" if index==0 else "explicit-cut" if cut else "lookahead-cut" if auto else "gop-bound" if key else "sampled-sad"
            if key:
                plan=Plan(index,self.generation,True,None,None,None,None,reason,())
            else:
                live=[(k,s) for k,s in enumerate(self.slots[:self.live_slots]) if s and s[1]==self.generation]
                need(len(live)==self.live_slots,"valid current generation slots")
                scores=tuple((k,s[0],sad(source,s[2])) for k,s in live)
                chosen=min(scores,key=(lambda v:(v[1],v[0])) if diagnostic_oldest else (lambda v:(v[2],-v[1],v[0])))
                k,refindex,_=chosen
                refresh=min(live,key=lambda v:(v[1][0],v[0]))[0]
                plan=Plan(index,self.generation,False,k,refindex,refresh,self.slots[k][2],"fixed-oldest-diagnostic" if diagnostic_oldest else reason,scores)
            self.active=plan
            return plan
        except BaseException:
            self.failed=True;raise
    def get(self,index,generation):
        need(not self.failed and self.active is not None and not self.active.key and self.active.index==index and self.active.generation==generation,"stale active reference")
        return self.active.reference
    def publish_selected(self,plan,recon):
        try:
            need(not self.failed and plan is self.active and plan.index==self.next_index and plan.generation==self.generation,"stale selected publication")
            need(type(recon) is bytes and len(recon)==self.frame_bytes,"complete filtered picture")
            if plan.key:
                result=super().publish(plan.index,True,recon);self.last_key=plan.index
            else:
                need(self.slots[plan.selected_slot]==(plan.selected_index,plan.generation,plan.reference),"reference changed before commit")
                self.slots[plan.refresh_slot]=(plan.index,self.generation,recon);self.next_index+=1
                result=[s[0] if s else None for s in self.slots]
            self.active=None;return result
        except BaseException:
            self.failed=True;raise
    def publish(self,index,key,recon):
        raise ValueError("selected transaction required")
    def abort(self):
        self.failed=True;self.active=None

def selected_header(plan,qindex,levels,cdef,restoration):
    need(not plan.key and 0<=plan.selected_slot<3 and 0<=plan.refresh_slot<3,"inter plan")
    _,fields=inter_header(qindex,levels,False,cdef,restoration)
    refs=list(range(7))
    refs[0],refs[plan.selected_slot]=refs[plan.selected_slot],refs[0]
    b=prior.Bits()
    for r in fields:
        name=r["name"];v=r["value"]
        if name=="refresh_frame_flags":v=1<<plan.refresh_slot
        elif name.startswith("ref_frame_idx["):v=refs[int(name[14:-1])]
        b.put(name,r["width"],v)
    return prior.obu(3,b.finish(160)),b.ledger
