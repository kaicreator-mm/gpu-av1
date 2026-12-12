"""Frame-local batched integer partition search, same context as AC inverse."""
import struct,os,time
from hashlib import sha256
from driver import I
from partition_mv import legal,native_candidate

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

def compact_spans(blocks,rows,used,capacity):
    need(type(used) is int and 0<=used<=capacity and len(rows)==28*len(blocks),"compact prediction bounds")
    spans=[]
    for (x,y,n),v in zip(blocks,struct.iter_unpack("<7i",rows)):
        off=v[6];fractional=bool(v[2]%16 or v[3]%16)
        if (y//2+1)*64>1080:
            need(v==(0,0,0,0,-1,-1,-1),"compact invisible prediction")
        elif fractional:
            extent=n*n*3//2
            need(0<=off<=used-extent and off%1536==0,"compact prediction offset")
            spans.append((off,off+extent))
        else:need(off==-1,"compact integer prediction")
    end=0
    for a,b in sorted(spans):
        need(a==end,"compact prediction gap/overlap");end=b
    need(end==used,"compact prediction coverage")
    return spans

class PartitionMotionGPU:
    def __init__(self,owner,*,fractional=None,shared_source=False,compact_prediction=False):
        self.owner=owner;self.g=owner.native.geometry;w,h=self.g
        need(self.g==(1920,1088),"native partition motion geometry")
        self.blocks=tuple(locations(self.g));n=len(self.blocks);frame=w*h*3//2
        need(type(shared_source) is bool and (not shared_source or owner.source_frame is not None and owner.source_frame.capacity==frame),"shared motion source scope")
        need(type(compact_prediction) is bool and (not compact_prediction or shared_source and fractional is True),"compact prediction scope")
        self.compact_prediction=compact_prediction
        self.shared_source=shared_source;self.source_bytes=frame
        # Keep kernel argument indices stable; slot zero aliases the owner.
        self.sizes=(0 if shared_source else frame,frame,min(n,CHUNK)*289*4,n*12)
        d=owner.d;self.score=d.function("partition_score16");self.reduce=d.function("partition_reduce16")
        self.scratch=max(d.scratch_bound(self.score,min(n,CHUNK)*289,128),d.scratch_bound(self.reduce,min(n,CHUNK),1))
        flag=os.environ.get("GPU_AV1_EXPERIMENTAL_PARTITION_FRACTIONAL","0")
        need(flag in ("0","1"),"fractional flag")
        need(fractional is None or type(fractional) is bool,"explicit fractional scope")
        self.fractional=flag=="1" if fractional is None else fractional;self.refined=None
        if self.fractional:
            self.frac=d.function("partition_refine16_packed" if compact_prediction else "partition_refine16")
            self.sizes+= ((n*28,480*12288,4) if compact_prediction else (n*24,n*6144))
            self.scratch=max(self.scratch,d.scratch_bound(self.frac,min(n,CHUNK),128))
            self.frac_stats=dict(frames=0,computed_blocks=0,searches=0,launches=0,download_bytes=0,wall_ms=0.0)
            if compact_prediction:self.frac_stats.update(compact_prediction=True,prediction_bytes=0,metadata_bytes=0,packed_regions=0,capacity=self.sizes[5])
        self.pair=None;self.table=None
        self.stats=dict(frames=0,searches=0,computed_blocks=0,launches=0,upload_bytes=0,download_bytes=0)
    def allocate(self):
        o=self.owner
        if self.shared_source:
            need(o.source_ptr is not None,"shared motion allocation")
            self.ps=[o.source_ptr,*o.d.reserve(list(self.sizes[1:]))]
        else:self.ps=o.d.reserve(list(self.sizes))
    def search(self,raw,ref,x,y,size,radius):
        o=self.owner;epoch=o.epoch.active
        need(epoch is not None and epoch[1]>=0 and radius==16,"motion search epoch/radius")
        need(type(raw) is bytes and type(ref) is bytes and len(raw)==len(ref)==self.source_bytes,"motion frame bytes")
        if self.pair is None:
            need(sha256(ref).digest()==o.epoch.reference_digest,"motion reference digest")
            d=o.d;p=self.ps;w,h=self.g;n=len(self.blocks)
            if self.shared_source:
                f=o.source_frame
                need(f.frame==epoch[0] and f.pixels is raw and not f.failed and not f.retired and p[0] is o.source_ptr,"shared motion source epoch/identity")
            else:d.upload(p[0],raw)
            d.upload(p[1],ref)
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
            if self.fractional:self.refine_frame()

            self.stats["frames"]+=1;self.stats["computed_blocks"]+=n;self.stats["launches"]+=launches
            self.stats["upload_bytes"]+=(1 if self.shared_source else 2)*self.source_bytes;self.stats["download_bytes"]+=self.sizes[3]
        need(self.pair[0]==epoch and self.pair[1] is raw and self.pair[2] is ref,"stale motion pair")
        need((x,y,size) in self.table,"motion block geometry")
        self.stats["searches"]+=1
        return self.table[x,y,size]
    def refine_frame(self):
        o=self.owner;d=o.d;p=self.ps;w,h=self.g;n=len(self.blocks);t=time.perf_counter()
        if self.compact_prediction:d.memset(p[6],0,4)
        else:d.memset(p[5],0,self.sizes[5])
        for first in range(0,n,CHUNK):
            count=min(CHUNK,n-first)
            d.invoke(self.frac,count,128,[p[0],p[1],p[3],p[4],p[5],*([p[6]] if self.compact_prediction else []),I(w),I(h),I(1080),I(first)],o.stream)
        d.record(o.done,o.stream);d.event_sync(o.done)
        rows=d.download(p[4],self.sizes[4])
        need(len(rows)==self.sizes[4],"fractional result length")
        if self.compact_prediction:
            counter=d.download(p[6],4);need(len(counter)==4,"compact prediction counter")
            used=struct.unpack("<I",counter)[0]
            spans=compact_spans(self.blocks,rows,used,self.sizes[5])
            pixels=d.download(p[5],used) if used else b""
            need(len(pixels)==used,"compact prediction extent")
            self.frac_stats["prediction_bytes"]+=used;self.frac_stats["metadata_bytes"]+=len(rows)+4
            self.frac_stats["packed_regions"]+=len(spans)
        else:
            pixels=d.download(p[5],self.sizes[5]);need(len(pixels)==self.sizes[5],"fractional result length")
        refined={}
        for i,(block,values) in enumerate(zip(self.blocks,struct.iter_unpack("<7i" if self.compact_prediction else "<6i",rows))):
            x,y,k=block;sy,sx,by,bx,se,be=values[:6];seed=(sy,sx);best=(by,bx)
            if (y//2+1)*64>1080:
                need(values[:6]==(0,0,0,0,-1,-1),"fractional invisible result")
                continue
            expected=self.table[block][0]
            if not native_candidate(expected,x,y,k,self.g,16,1080,True):expected=(0,0)
            need(seed==expected and native_candidate(best,x,y,k,self.g,16,1080,True) and 0<=be<=se<=k*k*3//2*65025,"fractional result domain")
            if seed!=(0,0):need(se==self.table[block][1],"fractional integer seed SSE")
            planes=None
            if any(v%16 for v in best):
                start=values[6] if self.compact_prediction else i*6144;nn=k*k
                planes=tuple(pixels[start+a:start+b] for a,b in ((0,nn),(nn,nn*5//4),(nn*5//4,nn*3//2)))
            refined[block]=(seed,best,se,be,planes)
        self.refined=refined
        self.frac_stats["frames"]+=1;self.frac_stats["computed_blocks"]+=len(refined)
        self.frac_stats["launches"]+=(n+CHUNK-1)//CHUNK;self.frac_stats["download_bytes"]+=len(rows)+len(pixels)+(4 if self.compact_prediction else 0)
        self.frac_stats["wall_ms"]+=(time.perf_counter()-t)*1000
    def refine(self,raw,ref,g,x,y,size,seed,radius,visible_height,predictions,candidate_scores):
        need(self.fractional and self.pair is not None and self.pair[0]==self.owner.epoch.active and self.pair[1] is raw and self.pair[2] is ref,"fractional frame pair")
        need(g==self.g and radius==16 and visible_height==1080 and (x,y,size) in self.refined,"fractional block")
        need(seed==self.table[x,y,size][0],"fractional seed")
        seed,best,se,be,planes=self.refined[x,y,size]
        if candidate_scores is not None:
            if seed!=(0,0):candidate_scores[seed]=se
            if best!=(0,0):candidate_scores[best]=be
        if predictions is not None and planes is not None:predictions[best]=planes
        self.frac_stats["searches"]+=1
        return best
    def publish(self,index):
        epoch=self.owner.epoch.active
        need(epoch is not None and epoch[0]==index,"motion publish epoch")
        need((epoch[1]<0 and self.pair is None) or (self.pair is not None and self.pair[0]==epoch),"motion frame missing or stale")
        self.table=None;self.pair=None;self.refined=None
    def report(self):
        return dict(**self.stats,**({"shared_source":True,"shared_source_frames":self.stats["frames"],"shared_source_bytes_avoided":self.stats["frames"]*self.source_bytes} if self.shared_source else {}),bytes=sum(self.sizes),active=self.pair is not None,scope="integer nonzero even-pixel search radius16; padded geometry",**({"fractional":dict(self.frac_stats)} if self.fractional else {}))
