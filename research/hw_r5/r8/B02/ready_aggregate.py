"""AV1-only pack aggregation of already-ready immutable numerical waves.

Not a scheduler or a lookahead policy. Callers must prove numerical readiness
before handing over waves; selected reconstruction/CDF publication remains
causal. Reuse existing motion-frontier validation and fixed resident ABI.
"""
import struct
from dataclasses import dataclass
from motion_frontier import prepare,MOTION
from candidate_frontier import Ticket
from schedule_portfolio import need

@dataclass(frozen=True)
class Batch:
    waves:tuple
    requests:tuple
    packed:tuple

def groups(waves):
    """Greedy bounded grouping, no reordering or waiting for future work."""
    need(type(waves) is tuple and waves,"ready wave collection")
    batch=[];ng=nc=0;epoch=None
    for w in waves:
        need(type(w) is tuple and w,"ready wave")
        n=len(w);c=sum(len(r.vectors) for r in w)
        need(1<=n<=MOTION.layout.groups and 1<=c<=MOTION.layout.candidates,"individual wave exceeds credit")
        k=(w[0].frame,w[0].reference_epoch,w[0].qindex)
        need(all((r.frame,r.reference_epoch,r.qindex)==k for r in w),"wave epoch")
        if batch and (k!=epoch or ng+n>MOTION.layout.groups or nc+c>MOTION.layout.candidates):
            yield tuple(batch);batch=[];ng=nc=0
        batch.append(w);ng+=n;nc+=c;epoch=k
    if batch:yield tuple(batch)

def pack(waves,scan,validate,resident):
    """Relocate existing 24-byte descriptors, preserving per-wave validation."""
    need(type(waves) is tuple and waves and tuple(groups(waves))==(waves,),"aggregate exceeds resident credit or epoch")
    first=waves[0][0]
    need(first.reference_epoch>=0,"inter-only lookahead; key predictor depends on reconstruction")
    seen=set();pieces=[];requests=[]
    for w in waves:
        for r in w:
            identity=(r.frame,r.reference_epoch,r.qindex,r.x,r.y,r.plane,r.ordinal,r.size,r.trial,r.child)
            need(identity not in seen,"duplicate numerical consumer")
            seen.add(identity);requests.append(r)
        pieces.append(prepare(w,scan,validate,resident))
    total=sum(len(ts) for _,_,ts in pieces)
    head=bytearray();payload=bytearray();tickets=[];out=0
    for raw,length,ts in pieces:
        old_header=24*len(ts);payload_base=24*total+len(payload)
        for i,t in enumerate(ts):
            off,local,count,old_out,source,stride=struct.unpack_from("<6I",raw,24*i)
            need(old_header<=off<len(raw) and old_out==t.offset and local==t.local,"inherited descriptor")
            head.extend(struct.pack("<6I",payload_base+off-old_header,local,count,out+old_out,source,stride))
            tickets.append(Ticket(t.request,t.local,out+t.offset))
        payload.extend(raw[old_header:]);out+=length
    raw=bytes(head+payload)
    need(len(raw)<=MOTION.layout.max_input and out<=MOTION.layout.max_output and len(tickets)==total,"aggregate resident layout")
    return Batch(waves,tuple(requests),(raw,out,tuple(tickets)))

def split(batch,results):
    """Map physical numeric results back to original ordered logical waves."""
    need(len(results)==len(batch.requests),"aggregate result extent")
    pos=0;out=[]
    for wave in batch.waves:
        value=tuple(results[pos:pos+len(wave)])
        for r,items in zip(wave,value,strict=True):
            need(len(items)==len(r.vectors) and all(z["ordinal"]==r.ordinal and z["status"] in ("OK","NONCONFORMING_ARITHMETIC") for z in items),"result identity")
        pos+=len(wave);out.append(value)
    need(pos==len(results),"aggregate retirement")
    return tuple(out)
