"""B02 executable identity and bounded ownership contract, not a runtime.

Only fixed admitted predictions can enter the pure numeric cache. A task
has an explicit trial/leaf identity; sharing a result requires equal numeric
inputs and a separate admitted consumer. Context and RD choices never cached.
"""
from dataclasses import dataclass
from hashlib import sha256
from dependency import need

def digest(v):
    return sha256(v).hexdigest()

@dataclass(frozen=True)
class NumericKey:
    frame: int
    reference: int | None
    qindex: int
    size: int
    source: str
    prediction: str
    zero: bool

    @classmethod
    def make(cls,frame,reference,qindex,size,source,prediction,zero):
        need(type(frame) is int and frame>=0 and (reference is None or frame>0 and reference==frame-1),"numeric epoch")
        need(type(qindex) is int and 0<=qindex<=255 and size in (16,32,64) and type(zero) is bool,"numeric profile")
        need(type(source) is bytes and type(prediction) is bytes and len(source)==len(prediction)==size*size,"numeric pixels")
        return cls(frame,reference,qindex,size,digest(source),digest(prediction),zero)

@dataclass(frozen=True)
class Consumer:
    frame: int
    sb: int
    trial: int
    x: int
    y: int
    plane: int
    size: int
    ordinal: int

@dataclass(frozen=True)
class Handle:
    slot: int
    generation: int

class Arena:
    """Explicit admission, single producer, one completion per consumer.

    Accounting is logical declared payload capacity, not Python heap or
    measured device memory. Actual bytes remain immutable. Reject stale,
    early release and unexpected consumer; no implicit cache fallback.
    """
    def __init__(self,frame,reference,slots,cap):
        need(type(slots) is int and slots>0 and type(cap) is int and cap>0,"arena budget")
        need(type(frame) is int and frame>=0 and (reference is None or frame>0 and reference==frame-1),"arena epoch")
        self.epoch=frame,reference;self.slots=slots;self.cap=cap
        self.generations=[0]*slots;self.live={};self.by_key={};self.admitted=set()
        self.used=0;self.peak=0;self.closed=False
    def admit(self,key,consumer,capacity):
        need(not self.closed and (key.frame,key.reference)==self.epoch and consumer.frame==key.frame,"arena epoch")
        need(consumer.size==key.size and consumer.plane in (0,1,2) and min(consumer.sb,consumer.trial,consumer.x,consumer.y,consumer.ordinal)>=0,"consumer domain")
        need(consumer not in self.admitted,"duplicate consumer")
        need(type(capacity) is int and capacity>0,"payload capacity")
        if key in self.by_key:
            h=self.by_key[key];e=self.entry(h);need(capacity==e["cap"],"shared capacity")
        else:
            need(len(self.live)<self.slots and self.used+capacity<=self.cap,"arena backpressure")
            slot=next(i for i in range(self.slots) if i not in self.live)
            self.generations[slot]+=1;h=Handle(slot,self.generations[slot])
            e=dict(handle=h,key=key,cap=capacity,state="reserved",value=None,pending=set(),active=set(),consumed=set())
            self.live[slot]=e;self.by_key[key]=h;self.used+=capacity;self.peak=max(self.peak,self.used)
        e["pending"].add(consumer);self.admitted.add(consumer)
        return h
    def entry(self,h):
        need(h.slot in self.live and self.live[h.slot]["handle"]==h,"stale handle")
        return self.live[h.slot]
    def begin(self,h):
        e=self.entry(h);need(e["state"]=="reserved","duplicate producer")
        e["state"]="in_flight"
    def publish(self,h,value):
        e=self.entry(h);need(e["state"]=="in_flight" and type(value) is bytes and 0<len(value)<=e["cap"],"invalid numeric completion")
        e["value"]=value;e["state"]="ready"
    def acquire(self,h,c):
        e=self.entry(h);need(e["state"]=="ready" and c in e["pending"],"unready or unadmitted consumer")
        e["pending"].remove(c);e["active"].add(c);return e["value"]
    def complete(self,h,c):
        e=self.entry(h);need(c in e["active"],"consumer not active")
        e["active"].remove(c);e["consumed"].add(c)
    def release(self,h):
        e=self.entry(h);need(e["state"]=="ready" and not e["pending"] and not e["active"],"early release")
        self.used-=e["cap"];del self.by_key[e["key"]];del self.live[h.slot]
    def close(self):
        need(not self.live and self.used==0,"live arena objects")
        self.closed=True
