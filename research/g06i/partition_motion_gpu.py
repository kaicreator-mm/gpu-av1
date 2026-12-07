"""Frame-local batched integer partition search, same context as AC inverse."""
import struct
from hashlib import sha256
from driver import I
from partition_mv import legal

def need(ok,msg):
    if not ok:raise RuntimeError(msg)

CHUNK=510

def locations(g):
    w,h=g
    for y in range(0,h//32,2):
        for x in range(0,w//32,2):
            yield x,y,64
            for j in range(2):
                for i in range(2):yield x+i,y+j,32

class PartitionMotionGPU:
    def __init__(self,owner):
        self.owner=owner;self.g=owner.native.geometry;w,h=self.g
        need(self.g==(1920,1088),"native partition motion geometry")
        self.blocks=tuple(locations(self.g));n=len(self.blocks);frame=w*h*3//2
        self.sizes=(frame,frame,min(n,CHUNK)*289*4,n*12)
        d=owner.d;self.score=d.function("partition_score16");self.reduce=d.function("partition_reduce16")
        self.scratch=max(d.scratch_bound(self.score,min(n,CHUNK)*289,128),d.scratch_bound(self.reduce,min(n,CHUNK),1))
        self.pair=None;self.table=None
        self.stats=dict(frames=0,searches=0,computed_blocks=0,launches=0,upload_bytes=0,download_bytes=0)
    def allocate(self):self.ps=self.owner.d.reserve(list(self.sizes))
    def search(self,raw,ref,x,y,size,radius):
        o=self.owner;epoch=o.epoch.active
        need(epoch is not None and epoch[1]>=0 and radius==16,"motion search epoch/radius")
        need(type(raw) is bytes and type(ref) is bytes and len(raw)==len(ref)==self.sizes[0],"motion frame bytes")
        if self.pair is None:
            need(sha256(ref).digest()==o.epoch.reference_digest,"motion reference digest")
            d=o.d;p=self.ps;w,h=self.g;n=len(self.blocks)
            d.upload(p[0],raw);d.upload(p[1],ref)
            launches=0
            for first in range(0,n,CHUNK):
                count=min(CHUNK,n-first)
                d.invoke(self.score,count*289,128,[p[0],p[1],p[2],I(w),I(h),I(first)],o.stream)
                d.invoke(self.reduce,count,1,[p[2],p[3],I(first)],o.stream)
                launches+=2
            d.record(o.done,o.stream);d.event_sync(o.done)
            result=d.download(p[3],self.sizes[3]);need(len(result)==self.sizes[3],"motion result length")
            table={}
            for block,(dy,dx,e) in zip(self.blocks,struct.iter_unpack("<iii",result)):
                a,b,k=block;v=(dy,dx)
                need(v!=(0,0) and legal(v,a,b,k,self.g,16) and 0<=e<=k*k*3//2*65025,"motion result domain")
                table[block]=(v,e)
            self.table=table;self.pair=(epoch,raw,ref)
            self.stats["frames"]+=1;self.stats["computed_blocks"]+=n;self.stats["launches"]+=launches
            self.stats["upload_bytes"]+=2*self.sizes[0];self.stats["download_bytes"]+=self.sizes[3]
        need(self.pair[0]==epoch and self.pair[1] is raw and self.pair[2] is ref,"stale motion pair")
        need((x,y,size) in self.table,"motion block geometry")
        self.stats["searches"]+=1
        return self.table[x,y,size]
    def publish(self,index):
        epoch=self.owner.epoch.active
        need(epoch is not None and epoch[0]==index,"motion publish epoch")
        need((epoch[1]<0 and self.pair is None) or (self.pair is not None and self.pair[0]==epoch),"motion frame missing or stale")
        self.table=None;self.pair=None
    def report(self):
        return dict(**self.stats,bytes=sum(self.sizes),active=self.pair is not None,scope="integer nonzero even-pixel search radius16; padded geometry, half-pel CPU")
