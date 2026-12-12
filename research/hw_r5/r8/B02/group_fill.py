"""Fill fixed resident batches with whole independent numerical groups.

Validate original logical waves once using the inherited same-leaf packer.
Never split a group's candidate vector list or change original consumer order.
No larger buffers, extra scheduler, or speculative context publication.
"""
import struct
from dataclasses import dataclass
from time import perf_counter_ns
from motion_frontier import prepare,MOTION
from candidate_frontier import Ticket
from ready_aggregate import Batch
from schedule_portfolio import need

DESC=struct.Struct("<6I")

@dataclass(frozen=True)
class Group:
    request:object
    payload:bytes
    source:int
    stride:int

def validated_groups(waves,scan,validate,resident):
    need(type(waves) is tuple and waves,"ready window")
    first=waves[0][0];epoch=(first.frame,first.reference_epoch,first.qindex)
    need(epoch[1]>=0,"inter-only ready window")
    seen=set();out=[]
    for wave in waves:
        raw,length,tickets=prepare(wave,scan,validate,resident)
        offset=0;out_offset=0;payload_offset=DESC.size*len(tickets)
        for r in wave:
            need((r.frame,r.reference_epoch,r.qindex)==epoch,"window epoch")
            key=(r.x,r.y,r.plane,r.ordinal,r.size,r.trial,r.child)
            need(key not in seen,"duplicate numerical consumer");seen.add(key)
            count=len(r.vectors)
            off,local,c,base,src,stride=DESC.unpack_from(raw,DESC.size*offset)
            extent=8+64*count+r.size*r.size
            need(off==payload_offset and off+extent<=len(raw),"group payload extent")
            for j in range(count):
                t=tickets[offset+j]
                need(t.request is r and t.local==j and t.offset==out_offset,"inherited ticket")
                need(DESC.unpack_from(raw,DESC.size*(offset+j))==(off,j,count,out_offset,src,stride),"inherited descriptor")
                out_offset+=12+r.size*r.size
            out.append(Group(r,raw[off:off+extent],src,stride))
            offset+=count;payload_offset+=extent
        need(offset==len(tickets) and out_offset==length and payload_offset==len(raw),"original wave retirement")
    return tuple(out)

def batches(waves,scan,validate,resident):
    # Validate complete bounded caller window before releasing any dispatch.
    ready=validated_groups(waves,scan,validate,resident)
    l=MOTION.layout
    group=[];nc=0
    def build(gs,count):
        head=bytearray(DESC.size*count);payload=bytearray();tickets=[];out=0;i=0
        for v in gs:
            r=v.request;c=len(r.vectors);off=len(head)+len(payload)
            payload.extend(v.payload)
            for j in range(c):
                DESC.pack_into(head,DESC.size*i,off,j,c,out,v.source,v.stride)
                tickets.append(Ticket(r,j,out));i+=1;out+=12+r.size*r.size
        raw=bytes(head+payload)
        need(i==count and len(raw)<=l.max_input and out<=l.max_output,"resident group fill layout")
        rs=tuple(v.request for v in gs)
        return Batch((rs,),rs,(raw,out,tuple(tickets)))
    for v in ready:
        c=len(v.request.vectors)
        need(1<=c<=l.candidates,"candidate group credit")
        if group and (len(group)==l.groups or nc+c>l.candidates):
            yield build(group,nc);group=[];nc=0
        group.append(v);nc+=c
    if group:yield build(group,nc)

def dispatch_waves(waves,scan,validate,resident,dispatch,*,on_pack=None):
    values=[];count=peak=0
    it=iter(batches(waves,scan,validate,resident))
    while True:
        start=perf_counter_ns()
        try:b=next(it)
        except StopIteration:break
        if on_pack is not None:on_pack(perf_counter_ns()-start)
        got=dispatch(b)
        need(len(got)==len(b.requests),"batch result extent")
        for r,items in zip(b.requests,got,strict=True):
            need(len(items)==len(r.vectors) and all(z["ordinal"]==r.ordinal and z["status"] in ("OK","NONCONFORMING_ARITHMETIC") for z in items),"result identity")
        values.extend(got);count+=1;peak=max(peak,len(b.requests))
    cursor=0;logical=[]
    for w in waves:
        logical.append((w,tuple(values[cursor:cursor+len(w)])));cursor+=len(w)
    need(cursor==len(values),"logical retirement")
    return tuple(logical),count,peak
