"""Bounded AV1 root-plane frontier: immutable numeric requests only.

A frontier belongs to one leaf trial and one motion hypothesis. No
prediction or entropy context is changed by executing these requests.
The caller consumes all results in its original causal order.
"""
from dataclasses import dataclass
import struct

MAX_GROUPS=3
MAX_CANDIDATES=6
MAX_INPUT=16*MAX_CANDIDATES+MAX_GROUPS*(8+128+2*4096)
MAX_OUTPUT=MAX_CANDIDATES*(12+4096)

def need(ok,msg):
    if not ok:raise RuntimeError(msg)

@dataclass(frozen=True)
class Request:
    frame:int
    x:int
    y:int
    plane:int
    ordinal:int
    size:int
    qindex:int
    src:bytes
    pred:bytes
    vectors:tuple
    trial:tuple=()
    reference_epoch:int=-1

@dataclass(frozen=True)
class Ticket:
    request:Request
    local:int
    offset:int

def plan(requests,scan_for,validate):
    need(type(requests) is tuple and 1<=len(requests)<=MAX_GROUPS,"frontier group bound")
    root=(requests[0].frame,requests[0].x,requests[0].y,requests[0].qindex,requests[0].trial,requests[0].reference_epoch)
    need(len({r.plane for r in requests})==len(requests),"duplicate frontier plane")
    need(all((r.frame,r.x,r.y,r.qindex,r.trial,r.reference_epoch)==root for r in requests),"mixed frontier epoch/leaf")
    need(all(r.plane in (0,1,2) and r.size in (16,32,64) and 0<=r.qindex<=255 and r.frame>=0 and r.x>=0 and r.y>=0 and r.ordinal>=0 for r in requests),"frontier domain")
    need(all(type(r.trial) is tuple and type(r.reference_epoch) is int and
             (r.reference_epoch==-1 or 0<=r.reference_epoch<r.frame) for r in requests),"frontier reference epoch")
    count=sum(len(r.vectors) for r in requests)
    need(1<=count<=MAX_CANDIDATES,"frontier candidate bound")
    header=bytearray();payload=bytearray();tickets=[];out_offset=0
    for r in requests:
        need(type(r.src) is bytes and type(r.pred) is bytes and len(r.src)==len(r.pred)==r.size*r.size,"frontier immutable pixels")
        need(type(r.vectors) is tuple and 1<=len(r.vectors)<=2,"frontier vector bound")
        scan=scan_for(r.size)
        for v in r.vectors:
            need(type(v) is tuple,"frontier immutable coefficients")
            validate(v,r.size);need(any(v[i] for i in scan[1:]),"frontier AC only")
        group_offset=16*count+len(payload)
        payload.extend(struct.pack("<"+"i"*(2+16*len(r.vectors)),r.size,r.qindex,*(v[i] for v in r.vectors for i in scan)))
        payload.extend(r.src);payload.extend(r.pred)
        for local in range(len(r.vectors)):
            header.extend(struct.pack("<IIII",group_offset,local,len(r.vectors),out_offset))
            tickets.append(Ticket(r,local,out_offset))
            out_offset+=12+r.size*r.size
    raw=bytes(header+payload)
    need(len(raw)<=MAX_INPUT and out_offset<=MAX_OUTPUT,"frontier buffer bound")
    return raw,out_offset,tuple(tickets)
