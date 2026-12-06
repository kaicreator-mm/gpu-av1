"""Bounded source-frame residency for the existing exact score operation."""
from candidate_frontier import Ticket,MAX_CANDIDATES,MAX_OUTPUT,need
import struct
from time import perf_counter_ns

MAX_INPUT=24*MAX_CANDIDATES+3*(8+128+4096)

class SourceFrame:
    def __init__(self,geometry):
        self.w,self.h=geometry
        self.capacity=self.w*self.h*3//2
        self.frame=None;self.pixels=None;self.uploads=0;self.groups=0;self.bytes_avoided=0
        self.failed=False;self.retired=False;self.upload_host_ns=0
    def begin(self,index,pixels,upload):
        need(not self.failed and not self.retired and self.frame is None and type(index) is int and index==self.uploads
             and type(pixels) is bytes and len(pixels)==self.capacity,"resident source begin")
        start=perf_counter_ns()
        try:upload(pixels)
        except BaseException:self.failed=True;raise
        self.upload_host_ns+=perf_counter_ns()-start
        self.frame=index;self.pixels=pixels;self.uploads+=1
    def region(self,r):
        need(not self.failed and not self.retired and self.frame==r.frame and self.pixels is not None,"resident source epoch")
        w=self.w if r.plane==0 else self.w//2
        h=self.h if r.plane==0 else self.h//2
        base=0 if r.plane==0 else self.w*self.h+(r.plane-1)*w*h
        if r.child:
            x,y=r.x*16+r.child[0]*16,r.y*16+r.child[1]*16
        else:
            unit=32 if r.plane==0 else 16
            x,y=r.x*unit,r.y*unit
        n=r.size
        need(0<=x and 0<=y and x+n<=w and y+n<=h,"resident source region")
        offset=base+y*w+x
        # Validate exact source identity against codec's immutable snapshot.
        need(b"".join(self.pixels[offset+j*w:offset+j*w+n] for j in range(n))==r.src,"resident source pixel identity")
        return offset,w
    def pack(self,requests,scan_for,count):
        header=bytearray();payload=bytearray();tickets=[];out_offset=0
        for r in requests:
            off,stride=self.region(r);scan=scan_for(r.size)
            group_offset=24*count+len(payload)
            payload.extend(struct.pack("<"+"i"*(2+16*len(r.vectors)),r.size,r.qindex,*(v[i] for v in r.vectors for i in scan)))
            payload.extend(r.pred)
            for local in range(len(r.vectors)):
                header.extend(struct.pack("<6I",group_offset,local,len(r.vectors),out_offset,off,stride))
                tickets.append(Ticket(r,local,out_offset));out_offset+=12+r.size*r.size
        raw=bytes(header+payload)
        need(len(tickets)==count and len(raw)<=MAX_INPUT and out_offset<=MAX_OUTPUT,"resident layout bound")
        return raw,out_offset,tuple(tickets)
    def completed(self,requests):
        self.groups+=len(requests);self.bytes_avoided+=sum(r.size*r.size for r in requests)
    def finish(self,index):
        need(not self.failed and self.frame==index,"resident source finish")
        self.frame=None;self.pixels=None
    def retire(self,confirmed):
        self.failed|=not confirmed
        if confirmed:self.retired=True;self.frame=None;self.pixels=None
    def report(self):
        return dict(capacity=self.capacity,uploads=self.uploads,upload_bytes=self.uploads*self.capacity,
                    upload_host_ns=self.upload_host_ns,groups=self.groups,source_bytes_avoided=self.bytes_avoided,active=self.frame,retired=self.retired,failed=self.failed)
