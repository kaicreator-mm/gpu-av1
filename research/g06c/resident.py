"""Bounded resident-coordinate task group; independent device output, no CPU fallback."""
import base64,binascii,collections,hashlib,json,struct,sys,time,statistics
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'g06b'))
from driver import Device,compile_kernel,U,F,C,CAP
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'g06a'))
from candidate import parse
from primitives import Invalid,fields,array,integer,require
MAX_INPUT=64*1024*1024
def sha(b):return hashlib.sha256(b).hexdigest()
def pack(fmt,v):return struct.pack('<'+str(len(v))+fmt,*v)
def unpack(fmt,b):return struct.unpack('<'+str(len(b)//struct.calcsize(fmt))+fmt,b)
def plane(p,offset):
    fields(p,('width','height','pitch','data'))
    w=integer(p['width'],1,1920);h=integer(p['height'],1,1080);pitch=integer(p['pitch'],w,w+256)
    text=p['data'];n=pitch*h
    require(type(text) is str and len(text)==4*((n+2)//3))
    try:b=base64.b64decode(text,validate=True)
    except (ValueError,binascii.Error):raise Invalid()
    require(len(b)==n and base64.b64encode(b).decode('ascii')==text)
    return (offset,pitch,w,h),b,sha(pack('I',[w,h,pitch])+b)
def coord(x,y,p):
    return integer(x,-64,p[2]+63),integer(y,-64,p[3]+63)
def key(k,refs):
    a=array(k,3,3);i=integer(a[0],0,len(refs)-1);x,y=coord(a[2],a[1],refs[i])
    return i,y,x
def validate(q):
    fields(q,('source','references','requests'))
    p,b,ident=plane(q['source'],0);planes=[p];chunks=[b];ids=[ident];offset=len(b)
    for v in array(q['references'],1,4):
        p1,b1,i1=plane(v,offset);planes.append(p1);chunks.append(b1);ids.append(i1);offset+=len(b1)
    require(offset<=11750400)
    requests=[]
    for req in array(q['requests'],1,128):
        fields(req,('x','y','width','height','metric','candidates','K','attempt_limit'),('fallback_key',))
        x,y=coord(req['x'],req['y'],p);w=integer(req['width'],1,64);h=integer(req['height'],1,64)
        m=req['metric'];require(type(m) is str and m in ('SAD','SSD'))
        k=integer(req['K'],1,16);cap=integer(req['attempt_limit'],0,128)
        groups=collections.Counter(key(c,planes[1:]) for c in array(req['candidates'],0,128))
        fb=key(req['fallback_key'],planes[1:]) if 'fallback_key' in req else None
        order=sorted(groups,key=lambda a:(a!=fb,a))
        admitted=[];attempted=0
        for a in order:
            if attempted+groups[a]>cap:break
            admitted.append(a);attempted+=groups[a]
        requests.append(dict(x=x,y=y,w=w,h=h,metric=m,k=k,groups=groups,fb=fb,order=order,admitted=admitted,attempted=attempted))
    return dict(planes=planes,data=b''.join(chunks),plane_ids=ids,requests=requests)
def descriptors(v,kind):
    assert kind in ('admitted','order')
    desc=[];mapping=[]
    for i,r in enumerate(v['requests']):
        for a in r[kind]:
            ref,y,x=a;ordinal=len(mapping);mapping.append((i,a))
            desc.extend((*v['planes'][0],*v['planes'][ref+1],r['x'],r['y'],x,y,r['w'],r['h'],int(r['metric']=='SSD'),ordinal))
    return desc,mapping
class Resident:
    def __init__(self,d,v):
        self.d=d;self.v=v;self.p=None;self.upload_count=0
        t=time.perf_counter_ns()
        self.p=d.reserve([len(v['data'])])[0]
        d.upload(self.p,v['data']);d.sync();self.upload_count=1
        self.setup_ms=(time.perf_counter_ns()-t)/1e6
    def close(self):
        if self.p is not None:self.d.release(self.p);self.p=None
    def run(self,desc,repeat=0):
        d=self.d;n=len(desc)//16
        if not n:return [],dict(launches=0,descriptor_bytes=0,output_bytes=0,kernel_ms=[],wall_ms=0)
        assert len(desc)==16*n and n<=16384 and repeat in (0,3)
        t=time.perf_counter_ns();raw=pack('i',desc);f=d.function('gather_cta')
        d.guard_scratch(d.scratch_bound(f,n,128),len(raw)+16*n)
        a,b=d.reserve([len(raw),16*n]);d.upload(a,raw);d.memset(b,255,16*n)
        e0,e1=d.event(),d.event()
        def execute():
            d.record(e0,None);d.invoke(f,n,128,[self.p,a,b,U(n)]);d.record(e1,None);d.event_sync(e1)
            ms=F();d.elapsed(C.byref(ms),e0,e1);return float(ms.value)
        if repeat:execute();samples=[execute() for _ in range(repeat)]
        else:samples=[execute()]
        out=unpack('Q',d.download(b,16*n));cost=[]
        for i in range(n):
            maxcost=desc[16*i+12]*desc[16*i+13]*(65025 if desc[16*i+14] else 255)
            if out[2*i]!=i or out[2*i+1]>maxcost:raise RuntimeError('device ordinal/cost invalid')
            cost.append(out[2*i+1])
        for x in (b,a):d.release(x)
        for e in (e0,e1):d.event_destroy(e);d.events=[x for x in d.events if x is not e]
        return cost,dict(launches=repeat+1,descriptor_bytes=len(raw),output_bytes=16*n,kernel_ms=samples,wall_ms=(time.perf_counter_ns()-t)/1e6)
def evaluate(v,run):
    # Work accounting intentionally separates budget-admitted work from uncharged comparator.
    scans={};diag={}
    for kind in ('admitted','order'):
        desc,mp=descriptors(v,kind)
        costs,stats=run(desc) if mp else ([],dict(launches=0,descriptor_bytes=0,output_bytes=0,kernel_ms=[],wall_ms=0))
        if len(costs)!=len(mp):raise RuntimeError('cost count mismatch')
        rows=[[] for _ in v['requests']]
        for (i,k),c in zip(mp,costs):rows[i].append((c,k))
        scans[kind]=rows;diag[kind]=stats
    results=[]
    for i,r in enumerate(v['requests']):
        a=scans['admitted'][i];u=scans['order'][i]
        chosen=sorted(a)[:r['k']];target=sorted(u)[:r['k']];keys={k for _,k in chosen};total=sum(r['groups'].values())
        fb=r['fb'];fs='NOT_REQUESTED' if fb is None else 'MISSING' if fb not in r['groups'] else 'VALID' if fb in r['admitted'] else 'CAP'
        results.append(dict(attempted=r['attempted'],evaluated=len(a),rejected=0,duplicates=r['attempted']-len(a),conflicts=0,
            unprocessed=total-r['attempted'],fallback_status=fs,completion='COMPLETE' if r['attempted']==total else 'CAP_REACHED',
            outcome='RESULT' if a else 'NO_RESULT',ranking=[dict(cost=c,key=list(k),metric=r['metric']) for c,k in chosen],
            recall_ratio=[sum(k in keys for _,k in target),len(target)] if target else None,
            regret=chosen[0][0]-target[0][0] if chosen and target else None,
            admitted_vector=[dict(key=list(k),cost=c) for c,k in a],universe_vector=[dict(key=list(k),cost=c) for c,k in u]))
    return dict(admission='ACCEPTED',plane_ids=v['plane_ids'],results=results),diag
def device_eval(v,d):
    if not any(r['order'] for r in v['requests']):return evaluate(v,None)[0],dict(plane_uploads=0,launches=0)
    resident=Resident(d,v)
    result,diag=evaluate(v,resident.run)
    resident.close()
    return result,dict(plane_uploads=resident.upload_count,plane_bytes=len(v['data']),setup_ms=resident.setup_ms,scans=diag,launches=d.launches)
