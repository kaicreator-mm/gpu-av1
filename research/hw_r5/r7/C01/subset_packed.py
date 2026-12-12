"""Select from already validated motion_frontier.prepare output.
Private adapter for the exact resident-motion-sparse16-v1 ABI.
No second coefficient validation, source-region extraction or prediction pack.
"""
import struct
from candidate_frontier import Ticket
from motion_frontier import MOTION
from schedule_portfolio import need

def subset_packed(packed,requests,indices):
    raw,length,tickets=packed
    need(type(indices) is tuple and indices and tuple(sorted(set(indices)))==indices
         and all(type(i) is int and 0<=i<len(requests) for i in indices),"subset indices")
    total=len(tickets);header_size=24*total
    selected=set(indices);new_count=sum(len(requests[i].vectors) for i in indices)
    need(type(raw) is bytes and 1<=total<=18 and header_size<len(raw)<=MOTION.layout.max_input,"packed extent")
    head=bytearray();payload=bytearray();out=[];cursor=header_size;pos=0;offset=0;new_offset=0
    for index,r in enumerate(requests):
        count=len(r.vectors);n=r.size
        segment=8+64*count+n*n
        need(1<=count<=2 and n in (16,32,64) and cursor+segment<=len(raw),"packed group extent")
        size,q=struct.unpack_from("<ii",raw,cursor)
        need((size,q)==(n,r.qindex),"packed group metadata")
        start=24*new_count+len(payload)
        if index in selected:payload.extend(raw[cursor:cursor+segment])
        for j in range(count):
            need(pos<total,"packed ticket extent")
            ticket=tickets[pos]
            group,local,nvec,old_offset,source,stride=struct.unpack_from("<6I",raw,24*pos)
            need(ticket.request is r and ticket.local==j and ticket.offset==offset and
                 (group,local,nvec,old_offset)==(cursor,j,count,offset),"packed ticket identity")
            if index in selected:
                head.extend(struct.pack("<6I",start,j,count,new_offset,source,stride))
                out.append(Ticket(r,j,new_offset));new_offset+=12+n*n
            pos+=1;offset+=12+n*n
        cursor+=segment
    need(pos==total and cursor==len(raw) and offset==length and len(out)==new_count,"packed closure")
    result=bytes(head+payload)
    need(0<len(result)<=MOTION.layout.max_input and 0<new_offset<=MOTION.layout.max_output,"subset bounds")
    return result,new_offset,tuple(out)
