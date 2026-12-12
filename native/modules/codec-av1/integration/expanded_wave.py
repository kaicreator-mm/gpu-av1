"""Expanded Q8 resident source, same-leaf cross-motion numeric waves."""
import struct
from contextlib import contextmanager
from pathlib import Path
from schedule_portfolio import need
from expanded_score import kernel_source,scan_tables
from wide_reference import INTERNAL,FRAME

MAX_GROUPS=9
MAX_AC=18
MAX_IN=24*MAX_AC+MAX_GROUPS*(8+256+4096)
MAX_OUT=MAX_AC*(12+4096)
ENTRY="""
extern "C" __global__ void expanded_resident32(const unsigned char* in,unsigned char* out,unsigned count,const unsigned char* frame){
    unsigned t=blockIdx.x;if(t>=count)return;
    const unsigned* h=reinterpret_cast<const unsigned*>(in)+6*t;
    __shared__ int matrix[4096],errors[64],failure;
    expanded_group(in+h[0],out+h[3],h[2],h[1],t,matrix,errors,&failure,frame+h[4],h[5]);
}
"""

def source(inverse,score,spec,prefix=32):
    entry=ENTRY if prefix==32 else ENTRY.replace('expanded_group','frequency64_group').replace('expanded_resident32','frequency64_resident')
    return kernel_source(inverse,score,spec,prefix)+entry

def region(r):
    w,h=INTERNAL
    stride=w if r.plane==0 else w//2
    height=h if r.plane==0 else h//2
    off=(0,w*h,w*h*5//4)[r.plane]
    x=r.x*(32 if r.plane==0 else 16);y=r.y*(32 if r.plane==0 else 16)
    need(0<=x<=stride-r.size and 0<=y<=height-r.size,'expanded source region')
    return off+y*stride+x,stride

def pack(requests,scans,validate,frame,index):
    from candidate_frontier import validate_wave,Ticket
    need(type(frame) is bytes and len(frame)==FRAME and type(requests) is tuple and 1<=len(requests)<=MAX_GROUPS,'expanded wave scope')
    prefix=len(scans[16]);need(prefix in (32,64) and all(len(s)==prefix for s in scans.values()),'expanded wave prefix')
    first=requests[0];root=(first.frame,first.x,first.y,first.qindex,first.reference_epoch)
    need(first.frame==index and first.qindex==8 and first.reference_epoch==index-1,'expanded wave epoch')
    groups=[];last=-1;seen=set();regions={}
    for r in requests:
        need((r.frame,r.x,r.y,r.qindex,r.reference_epoch)==root and not r.child,'expanded same leaf wave')
        t=r.trial
        need(type(t) is tuple and len(t)==3 and t[0] in (32,64) and type(t[1]) is tuple and len(t[1])==2 and all(type(v) is int for v in t[1]) and type(t[2]) is int and 0<=t[2]<3,'expanded motion trial')
        need(t[0]==first.trial[0] and r.plane in (0,1,2) and r.size==(t[0] if r.plane==0 else t[0]//2),'expanded plane size')
        need(index>0 or t[1:]==((0,0),0),'expanded key trial')
        need(t[2]>=last and (t[2],r.plane) not in seen,'expanded order/duplicate')
        if t[2]!=last:groups.append([]);last=t[2]
        elif groups[-1]:need(t==groups[-1][0].trial and r.plane>groups[-1][-1].plane,'expanded plane order')
        seen.add((t[2],r.plane));groups[-1].append(r)
        if r.plane not in regions:
            off,stride=region(r)
            need(r.src==b''.join(frame[off+i*stride:off+i*stride+r.size] for i in range(r.size)),'expanded resident source mismatch')
            regions[r.plane]=(off,stride,r.src,r.ordinal)
        else:need((r.src,r.ordinal)==regions[r.plane][2:],'expanded source/ordinal drift')
    count=sum(validate_wave(tuple(g),lambda n:scans[n],validate) for g in groups)
    need(1<=count<=MAX_AC,'expanded AC bound')
    head=bytearray();payload=bytearray();tickets=[];out=0;expanded=0
    for r in requests:
        scan=scans[r.size];off,stride=regions[r.plane][:2]
        pos=24*count+len(payload);vs=[tuple(v[i] for i in scan) for v in r.vectors]
        payload.extend(struct.pack('<'+'i'*(2+prefix*len(vs)),r.size,8,*(x for v in vs for x in v)));payload.extend(r.pred)
        for j,v in enumerate(vs):
            expanded+=int(any(v[16:]) or any(abs(x)>63 for x in v[1:]))
            head.extend(struct.pack('<6I',pos,j,len(vs),out,off,stride));tickets.append(Ticket(r,j,out));out+=12+r.size*r.size
    raw=bytes(head+payload)
    need(len(tickets)==count and len(raw)<=MAX_IN+MAX_GROUPS*8*(prefix-32) and out<=MAX_OUT,'expanded wave extent')
    return raw,out,tuple(tickets),expanded

class Wave32:
    def __init__(self,d,spec,validate,prefix=32):
        self.d=d;self.scans=scan_tables(spec,prefix);self.validate=validate
        self.in_cap=MAX_IN+MAX_GROUPS*8*(prefix-32)
        self.kernel=d.function('expanded_resident32' if prefix==32 else 'frequency64_resident');self.ps=d.reserve([self.in_cap,MAX_OUT,FRAME])
        self.index=-1;self.frame=None;self.pending=None;self.failed=False;self.motion_owner=None
        self.stats=dict(frames=0,waves=0,groups=0,candidates=0,expanded_candidates=0,upload_bytes=0,download_bytes=0,source_upload_bytes=0,source_bytes_avoided=0,peak_groups=0,peak_ac=0)
    def encode(self,encoder,raw,index,native,*a,**kw):
        need(not self.failed and self.pending is None and self.frame is None and index==self.index+1 and type(raw) is bytes and len(raw)==FRAME,'expanded frame admission')
        try:
            if self.motion_owner is not None:
                f=self.motion_owner.source_frame
                need(f.frame==index and f.pixels is raw and not f.retired and not self.motion_owner.failed,'expanded shared source identity')
            self.d.upload(self.ps[2],raw);self.d.sync();self.index=index;self.frame=raw
            self.stats['source_upload_bytes']+=len(raw)
            result=encoder(raw,index,native,*a,**kw)
            need(self.pending is None,'expanded wave unconsumed')
            self.stats['frames']+=1;return result
        except BaseException:self.failed=True;raise
        finally:self.frame=None
    def transfer(self,raw,length,count):
        from driver import U
        d=self.d;d.guard_scratch(d.scratch_bound(self.kernel,count,64),self.in_cap+MAX_OUT+FRAME)
        d.upload(self.ps[0],raw);d.memset(self.ps[1],255,length)
        d.invoke(self.kernel,count,64,[self.ps[0],self.ps[1],U(count),self.ps[2]],None);d.sync()
        return d.download(self.ps[1],length)
    def submit(self,requests):
        need(not self.failed and self.frame is not None and self.pending is None,'expanded wave transaction')
        try:
            raw,length,tickets,expanded=pack(requests,self.scans,self.validate,self.frame,self.index)
            count=len(tickets);data=self.transfer(raw,length,count);results=[]
            for i,t in enumerate(tickets):
                r=t.request;n=r.size;o=t.offset;ticket,e,sse=struct.unpack_from('<iii',data,o)
                need(ticket==i and e>=0,'expanded wave ticket/status')
                if e:
                    axis,v=divmod(e-1,64*4096);vec,rem=divmod(v,4096);stage,op=divmod(rem-1,128);op,comp=divmod(op,2)
                    need(axis in (0,1) and 0<=vec<n and 2<=stage<=31 and sse==-1,'expanded wave arithmetic failure')
                    results.append(dict(ordinal=r.ordinal,status='NONCONFORMING_ARITHMETIC',axis=('row','column')[axis],vector=vec,stage=stage,operation=op,component=comp))
                else:
                    need(0<=sse<=n*n*65025,'expanded wave SSE')
                    results.append(dict(ordinal=r.ordinal,status='OK',recon=list(data[o+12:o+12+n*n]),sse=sse))
            s=self.stats;s['waves']+=1;s['groups']+=len(requests);s['candidates']+=count;s['expanded_candidates']+=expanded
            s['upload_bytes']+=len(raw);s['download_bytes']+=length;s['source_bytes_avoided']+=sum(len(r.src) for r in requests)
            s['peak_groups']=max(s['peak_groups'],len(requests));s['peak_ac']=max(s['peak_ac'],count)
            token=object();self.pending=[token,requests,tuple(results),0,0];return token
        except BaseException:self.failed=True;raise
    def consume(self,token,r):
        try:
            p=self.pending
            need(not self.failed and p is not None and p[0] is token and p[1][p[3]] is r,'expanded wave consume identity/order')
            a=p[4];b=a+len(r.vectors);result=list(p[2][a:b]);p[3]+=1;p[4]=b
            if p[3]==len(p[1]):
                need(b==len(p[2]),'expanded wave consumption extent');self.pending=None
            return result
        except BaseException:self.failed=True;raise
    def finish(self,frames,*,dependent_key_launches=0):
        need(type(dependent_key_launches) is int and 0<=dependent_key_launches<=9330,'expanded dependent key launch scope')
        s=self.stats
        m=self.motion_owner.finish(frames) if self.motion_owner is not None else None
        need(not self.failed and self.frame is None and self.pending is None and s['frames']==frames and self.d.launches==s['waves']+(m['launches'] if m is not None else 0)+dependent_key_launches and s['source_upload_bytes']==frames*FRAME and s['groups']>s['waves'] and s['expanded_candidates']>0,'expanded wave completion')
        return dict(s,launches_saved=s['groups']-s['waves'],**({'dependent_key_launches':dependent_key_launches} if dependent_key_launches else {}),**({'resident_motion':m} if m is not None else {}))

@contextmanager
def wave_scope(cubin,spec,validate,prefix=32):
    from driver import Device
    d=Device(Path(cubin).read_bytes())
    try:yield Wave32(d,spec,validate,prefix)
    finally:
        cleanup=d.close();need(d.context_destroyed and not cleanup,'expanded wave cleanup')
