"""Developer tests, not independently sealed expected fixtures."""
import base64,random,copy,json,subprocess,sys,hashlib
from pathlib import Path
from resident import Device,compile_kernel,validate,evaluate,device_eval,descriptors,Invalid,Resident
rng=random.Random(610)
def plane(w,h,pitch,fill=None):
    raw=bytearray([231])*(pitch*h)
    for y in range(h):
        raw[y*pitch:y*pitch+w]=rng.randbytes(w) if fill is None else bytes([fill])*w
    return dict(width=w,height=h,pitch=pitch,data=base64.b64encode(raw).decode())
def refcost(q,r,k):
    a=q['source'];b=q['references'][k[0]];ad=base64.b64decode(a['data']);bd=base64.b64decode(b['data'])
    def get(p,d,x,y):return d[min(max(y,0),p['height']-1)*p['pitch']+min(max(x,0),p['width']-1)]
    return sum((get(a,ad,r['x']+x,r['y']+y)-get(b,bd,k[2]+x,k[1]+y))**2 if r['metric']=='SSD' else abs(get(a,ad,r['x']+x,r['y']+y)-get(b,bd,k[2]+x,k[1]+y)) for y in range(r['height']) for x in range(r['width']))
def expected(q):
    out=[]
    for r in q['requests']:
        counts={tuple(x):r['candidates'].count(x) for x in r['candidates']}
        fb=tuple(r['fallback_key']) if 'fallback_key' in r else None
        order=sorted(counts,key=lambda x:(x!=fb,x));used=0;ad=[]
        un=[(refcost(q,r,k),k) for k in order]
        for v,k in un:
            if used+counts[k]>r['attempt_limit']:break
            used+=counts[k];ad.append((v,k))
        k=r['K'];top=sorted(ad)[:k];tar=sorted(un)[:k]
        out.append(dict(attempted=used,evaluated=len(ad),rejected=0,duplicates=used-len(ad),conflicts=0,unprocessed=len(r['candidates'])-used,
            fallback_status='NOT_REQUESTED' if fb is None else 'MISSING' if fb not in counts else 'VALID' if any(x[1]==fb for x in ad) else 'CAP',
            completion='COMPLETE' if used==len(r['candidates']) else 'CAP_REACHED',outcome='RESULT' if ad else 'NO_RESULT',
            ranking=[dict(cost=c,key=list(k),metric=r['metric']) for c,k in top],
            recall_ratio=[sum(x[1] in {z[1] for z in top} for x in tar),len(tar)] if tar else None,
            regret=top[0][0]-tar[0][0] if top and tar else None,
            admitted_vector=[dict(key=list(k),cost=c) for c,k in ad],universe_vector=[dict(key=list(k),cost=c) for c,k in un]))
    return out
def build(n=16,contrast=False):
    p=plane(17,13,29,0 if contrast else None);refs=[plane(1,1,9,255),plane(31,21,48,255 if contrast else None),plane(13,9,19,255 if contrast else None)]
    rr=[]
    for i in range(n):
        a=[0,-64,-64];b=[1,84,94];c=[2,0,0];d=[1,-1,30]
        keys=[a,b,c,d,c,a] if i%5 else []
        r=dict(x=-64 if i%2 else 80,y=76 if i%3 else -64,width=[1,7,64,13][i%4],height=[1,13,64,7][i%4],metric='SSD' if i%2 else 'SAD',candidates=keys,K=1+i%16,attempt_limit=[0,1,2,4,128][i%5])
        if i%3:r['fallback_key']=c if i%3==1 else [1,0,0]
        rr.append(r)
    if contrast:rr.append(dict(x=0,y=0,width=64,height=64,metric='SSD',candidates=[[0,0,0]],K=1,attempt_limit=1))
    return dict(source=p,references=refs,requests=rr)
def main():
    qs=[build(16),build(23,True),build(128)]
    with Device(compile_kernel(Path(__file__).with_name('gather.cu').read_bytes())) as d:
        total=vec=0
        for q in qs:
            v=validate(q);out,diag=device_eval(v,d);exp=expected(q);assert out['results']==exp
            for pp,ident in zip([q['source'],*q['references']],out['plane_ids']):
                import struct
                assert ident==hashlib.sha256(struct.pack('<III',pp['width'],pp['height'],pp['pitch'])+base64.b64decode(pp['data'])).hexdigest()
            total+=len(exp);vec+=sum(len(r['admitted_vector'])+len(r['universe_vector']) for r in exp)
        # Genuine empty and cap-zero nonempty distinction.
        q=build(1);v=validate(q);before=d.launches;out,diag=device_eval(v,d);assert d.launches==before and diag['plane_uploads']==0
        q['requests'][0]['candidates']=[[0,0,0]];v=validate(q);out,diag=device_eval(v,d);assert diag['scans']['admitted']['launches']==0 and diag['scans']['order']['launches']==1
        print(json.dumps(dict(requests=total,exact_vector_entries=vec,explicit_peak=d.peak,scratch_peak=d.scratch_peak_bound,launches=d.launches)),flush=True)
    bad=[]
    q=build(2)
    for field,value in [('width',0),('height',1081),('pitch',1),('data','AA=='),('width',True)]:
        b=copy.deepcopy(q);b['source'][field]=value;bad.append(b)
    for field,value in [('x',82),('width',65),('height',0),('metric','MSE'),('K',0),('attempt_limit',129),('candidates',[[3,0,0]]),('candidates',[[0,0,65]]),('candidates',[[0,False,0]])]:
        b=copy.deepcopy(q);b['requests'][0][field]=value;bad.append(b)
    for b in bad:
        try:validate(b)
        except Invalid:pass
        else:raise AssertionError('invalid accepted')
    print('C01_DEVELOPER_PASS',len(bad),'invalid schema cases',flush=True)
if __name__=='__main__':main()
