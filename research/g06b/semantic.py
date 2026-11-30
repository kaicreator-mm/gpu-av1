"""Host semantic adapter for B01/B02. GPU trial outputs supply all costs/states."""
from collections import defaultdict
import struct
from pathlib import Path
import sys
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'g06a'))
from primitives import Invalid,require,fields,array,integer,key,patch,state,encode_state,x01_invalid,x03_invalid,MAX_VERSION

def pack(fmt,x):return struct.pack('<'+str(len(x))+fmt,*x)
def unpack(fmt,b):return struct.unpack('<'+str(len(b)//struct.calcsize(fmt))+fmt,b)

def metric_gpu(q,device,variant='metric_cta'):
    fields(q,('metric','source','candidates','K','attempt_limit'),('fallback_key',))
    metric=q['metric'];require(metric in ('SAD','SSD'))
    k=integer(q['K'],1,16);limit=integer(q['attempt_limit'],0,128)
    src,_=patch(q['source'],True)
    fb=key(q['fallback_key']) if 'fallback_key' in q else None
    groups=defaultdict(list)
    for v in array(q['candidates'],0,128):
        a,valid=patch(v);groups[key(v['key'])].append((a,valid and a[:2]==src[:2]))
    order=sorted(groups,key=lambda x:(x!=fb,x))
    def scan(cap):
        attempted=evaluated=rejected=duplicates=conflicts=0
        reps=[]
        fs='NOT_REQUESTED' if fb is None else 'MISSING' if fb not in groups else 'CAP'
        for ident in order:
            g=groups[ident];n=len(g)
            if attempted+n>cap:break
            attempted+=n
            if any(x[0]!=g[0][0] for x in g):
                conflicts+=n;rejected+=n;status='CONFLICT'
            else:
                duplicates+=n-1
                if not g[0][1]:rejected+=1;status='INVALID'
                else:evaluated+=1;reps.append((ident,g[0][0][2]));status='VALID'
            if ident==fb:fs=status
        scores=[]
        if reps:
            data=bytearray(src[2]);desc=[];n=len(src[2])
            for ident,values in reps:
                desc.extend([0,len(data),n,int(metric=='SSD')]);data.extend(values)
            grid=len(reps) if variant=='metric_cta' else (len(reps)+127)//128
            raw,_=device().compute(variant,[bytes(data),pack('I',desc)],8*len(reps),len(reps),128,grid,repeats=0)
            costs=unpack('Q',raw);ceiling=n*(65025 if metric=='SSD' else 255)
            if len(costs)!=len(reps) or any(v>ceiling for v in costs):raise RuntimeError('invalid device cost')
            scores=sorted((v,r[0]) for v,r in zip(costs,reps))
        return scores,dict(attempted=attempted,evaluated=evaluated,rejected=rejected,duplicates=duplicates,conflicts=conflicts,unprocessed=len(q['candidates'])-attempted,fallback_status=fs)
    scores,counts=scan(limit);full,_=scan(128)
    chosen=scores[:k];target=full[:k];keys={i for _,i in chosen}
    return dict(**counts,completion='CAP_REACHED' if counts['unprocessed'] else 'COMPLETE',outcome='RESULT' if scores else 'NO_RESULT',
                ranking=[dict(cost=c,key=list(i),metric=metric) for c,i in chosen],
                recall_ratio=[sum(i in keys for _,i in target),len(target)] if target else None,
                regret=scores[0][0]-full[0][0] if scores and full else None)

def transaction_gpu(q,device):
    fields(q,('base','live','cancel','candidates','step_limit','representation','overlay_limit'),('fallback_id',))
    base,v=state(q['base']);live,lv=state(q['live'])
    require(type(q['cancel']) is bool)
    if lv==v and live!=base:return x03_invalid(encode_state(live,lv))
    limit=integer(q['step_limit'],0,64);rep=q['representation'];require(rep in ('FULL','OVERLAY'))
    dirty=integer(q['overlay_limit'],0,14)
    fb=integer(q['fallback_id'],0,255) if 'fallback_id' in q else None
    paths={}
    for c in array(q['candidates'],0,8):
        fields(c,('id','steps'),('depth',));ident=integer(c['id'],0,255);require(ident not in paths)
        if 'depth' in c:integer(c['depth'],0,3)
        steps=[]
        for s in array(c['steps'],1,8):
            fields(s,('i','j','delta','mode','symbol','target'))
            steps.append(tuple(integer(s[f],lo,hi) for f,lo,hi in [('i',0,3),('j',0,3),('delta',-255,255),('mode',0,15),('symbol',0,3),('target',0,255)]))
        paths[ident]=steps
    order=sorted(paths,key=lambda x:(x!=fb,x));reserved=executed=success=0;selected=[];inp=[]
    for ident in order:
        steps=paths[ident]
        if reserved+len(steps)>limit:break
        reserved+=len(steps);selected.append(ident)
        inp+=list(base)+[len(steps),int(rep=='OVERLAY'),dirty]+[x for s in steps for x in s]+[0]*(48-6*len(steps))
    rows=[]
    if selected:
        raw,_=device().compute('trial',[pack('i',inp)],76*len(selected),len(selected),128,(len(selected)+127)//128,repeats=0)
        flat=unpack('I',raw);rows=[flat[i:i+19] for i in range(0,len(flat),19)]
        if len(rows)!=len(selected):raise RuntimeError('trial count')
    winner=None;records=[];fs='NOT_REQUESTED' if fb is None else 'MISSING' if fb not in paths else 'CAP'
    for ordinal,(ident,row) in enumerate(zip(selected,rows)):
        status,n,cost,mat,idx,*st=row
        if idx!=ordinal or status not in (0,1,2) or not 1<=n<=len(paths[ident]) or cost>520608 or mat>1 or (rep=='FULL' and mat!=0):raise RuntimeError('trial device record')
        if status==0:
            if n!=len(paths[ident]) or any(x>bound for x,bound in zip(st,[255]*4+[15]*4+[32]*4+[65535]*2)):raise RuntimeError('trial state')
            success+=1
            if winner is None or (cost,ident)<winner[:2]:winner=(cost,ident,st)
        elif cost or any(st):raise RuntimeError('invalid trial payload')
        executed+=n;disp=['VALID','RANGE','OVERFLOW'][status]
        records.append(dict(id=ident,cost=None if status else cost,disposition=disp,materializations=mat,logical_bytes_copied=56*mat))
        if ident==fb:fs=disp
    if winner is None:outcome='NO_RESULT'
    elif q['cancel']:outcome='CANCELLED'
    elif lv!=v:outcome='STALE'
    elif v==MAX_VERSION:outcome='VERSION_OVERFLOW'
    else:outcome='PUBLISHED'
    published=outcome=='PUBLISHED'
    return dict(attempts=len(records),candidates=records,completion='CAP_REACHED' if len(records)<len(order) else 'COMPLETE',
                fallback_status=fs,outcome=outcome,public_state=encode_state(winner[2],v+1) if published else encode_state(live,lv),
                publication_count=int(published),rejected=len(records)-success,steps_executed=executed,steps_reserved=reserved,
                steps_unused_reserved=reserved-executed,successful=success,unprocessed_ids=order[len(records):],
                winner_cost=winner[0] if winner else None,winner_id=winner[1] if winner else None)

def evaluate(exp,q,device,variant='metric_cta'):
    try:
        if exp=='X01-A':return metric_gpu(q,device,variant)
        if exp=='X03-A':return transaction_gpu(q,device)
        raise ValueError('unsupported experiment')
    except Invalid:
        if exp=='X01-A':return x01_invalid()
        live=None
        if isinstance(q,dict) and 'live' in q:
            try:live=encode_state(*state(q['live']))
            except Invalid:pass
        return x03_invalid(live)
