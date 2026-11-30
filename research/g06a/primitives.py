"""Bounded synthetic CPU primitives. No AV1 normative or performance claim."""
from collections import defaultdict

class Invalid(ValueError):
    pass

def require(condition):
    if not condition:
        raise Invalid("invalid request")

def integer(v, lo, hi):
    require(type(v) is int and lo <= v <= hi)
    return v

def fields(v, required, optional=()):
    require(type(v) is dict and set(required) <= v.keys() <= set(required) | set(optional))

def array(v, lo, hi):
    require(type(v) is list and lo <= len(v) <= hi)
    return v

def key(v):
    array(v, 3, 3)
    return (integer(v[0],0,7), integer(v[1],-64,64), integer(v[2],-64,64))

def patch(v, source=False):
    fields(v, ('w','h','samples') if source else ('w','h','samples','key'))
    require(type(v['w']) is int and type(v['h']) is int)
    a = array(v['samples'],0,4096)
    require(all(type(x) is int for x in a))
    valid = 1 <= v['w'] <= 64 and 1 <= v['h'] <= 64 and len(a) == v['w']*v['h'] and all(0<=x<=255 for x in a)
    if source:
        require(valid)
    return (v['w'],v['h'],tuple(a)),valid

def x01_invalid():
    return dict(outcome="INVALID_REQUEST",completion="COMPLETE",attempted=0,evaluated=0,rejected=0,duplicates=0,conflicts=0,unprocessed=0,fallback_status="NOT_REQUESTED",ranking=[],recall_ratio=None,regret=None)

def x01(q):
    fields(q,('metric','source','candidates','K','attempt_limit'),('fallback_key',))
    metric=q['metric']; require(metric in ('SAD','SSD'))
    k=integer(q['K'],1,16); limit=integer(q['attempt_limit'],0,128)
    src,_=patch(q['source'],True)
    fallback=key(q['fallback_key']) if 'fallback_key' in q else None
    groups=defaultdict(list)
    for v in array(q['candidates'],0,128):
        a,valid=patch(v)
        groups[key(v['key'])].append((a,valid and a[:2]==src[:2]))
    order=sorted(groups,key=lambda x:(x!=fallback,x))
    def scan(cap):
        attempted=evaluated=rejected=duplicates=conflicts=0
        scores=[]
        fs='NOT_REQUESTED' if fallback is None else 'MISSING' if fallback not in groups else 'CAP'
        for ident in order:
            g=groups[ident]; n=len(g)
            if attempted+n>cap: break
            attempted+=n
            if any(x[0]!=g[0][0] for x in g):
                conflicts+=n; rejected+=n; state='CONFLICT'
            else:
                duplicates+=n-1
                if not g[0][1]:
                    rejected+=1; state='INVALID'
                else:
                    diffs=(x-y for x,y in zip(src[2],g[0][0][2]))
                    cost=sum(abs(d) for d in diffs) if metric=='SAD' else sum(d*d for d in diffs)
                    if not 0<=cost<=2**64-1: raise ArithmeticError("metric overflow")
                    evaluated+=1; scores.append((cost,ident)); state='VALID'
            if ident==fallback: fs=state
        scores.sort()
        return scores,dict(attempted=attempted,evaluated=evaluated,rejected=rejected,duplicates=duplicates,conflicts=conflicts,unprocessed=len(q['candidates'])-attempted,fallback_status=fs)
    scores,counts=scan(limit)
    # Separate bounded full-universe research comparator, not charged to candidate search.
    full,_=scan(128)
    chosen=scores[:k]; target=full[:k]
    keys={x[1] for x in chosen}
    return dict(**counts,completion='CAP_REACHED' if counts['unprocessed'] else 'COMPLETE',
        outcome='RESULT' if scores else 'NO_RESULT',
        ranking=[dict(cost=c,key=list(i),metric=metric) for c,i in chosen],
        recall_ratio=[sum(i in keys for _,i in target),len(target)] if target else None,
        regret=scores[0][0]-full[0][0] if scores and full else None)

MAX_VERSION=2**64-1

def state(v):
    fields(v,('R','S','P','C','N','version'))
    a=[]
    for field,hi in [('R',255),('S',15),('P',32)]:
        a.extend(integer(x,0,hi) for x in array(v[field],4,4))
    a.extend(integer(v[f],0,65535) for f in ('C','N'))
    return tuple(a),integer(v['version'],0,MAX_VERSION)

def encode_state(a,v):
    return dict(R=list(a[:4]),S=list(a[4:8]),P=list(a[8:12]),C=a[12],N=a[13],version=v)

class PrivateState:
    """One candidate-private state, bounded 14-field overlay then materialization."""
    def __init__(self,base,representation,limit):
        self.base=base
        self.full=list(base) if representation=='FULL' else None
        self.overlay={}
        self.limit=limit
        self.materializations=0

    def read(self,i):
        return self.full[i] if self.full is not None else self.overlay.get(i,self.base[i])

    def write_step(self,updates):
        if self.full is None:
            changes={i:v for i,v in updates.items() if self.read(i)!=v}
            if len(self.overlay.keys()|changes.keys())>self.limit:
                self.full=list(self.snapshot())
                self.overlay.clear()
                self.materializations+=1
            else:
                self.overlay.update(changes)
                return
        for i,v in updates.items():
            self.full[i]=v

    def snapshot(self):
        return tuple(self.read(i) for i in range(14))

def x03_invalid(live=None):
    return dict(outcome='INVALID_REQUEST',attempts=0,candidates=[],completion='COMPLETE',fallback_status='NOT_REQUESTED',
                public_state=live,publication_count=0,rejected=0,steps_executed=0,steps_reserved=0,
                steps_unused_reserved=0,successful=0,unprocessed_ids=[],winner_cost=None,winner_id=None)

def x03(q):
    fields(q,('base','live','cancel','candidates','step_limit','representation','overlay_limit'),('fallback_id',))
    base,v=state(q['base']); live,lv=state(q['live'])
    require(type(q['cancel']) is bool)
    if lv==v and live!=base: return x03_invalid(encode_state(live,lv))
    limit=integer(q['step_limit'],0,64)
    rep=q['representation']; require(rep in ('FULL','OVERLAY'))
    dirty=integer(q['overlay_limit'],0,14)
    fallback=integer(q['fallback_id'],0,255) if 'fallback_id' in q else None
    paths={}
    for c in array(q['candidates'],0,8):
        fields(c,('id','steps'),('depth',))
        ident=integer(c['id'],0,255); require(ident not in paths)
        if 'depth' in c: integer(c['depth'],0,3)
        steps=[]
        for s in array(c['steps'],1,8):
            fields(s,('i','j','delta','mode','symbol','target'))
            steps.append(tuple(integer(s[f],lo,hi) for f,lo,hi in [('i',0,3),('j',0,3),('delta',-255,255),('mode',0,15),('symbol',0,3),('target',0,255)]))
        paths[ident]=steps
    order=sorted(paths,key=lambda x:(x!=fallback,x))
    reserved=executed=success=0; records=[]; winner=None
    fs='NOT_REQUESTED' if fallback is None else 'MISSING' if fallback not in paths else 'CAP'
    for ident in order:
        steps=paths[ident]
        if reserved+len(steps)>limit: break
        reserved+=len(steps)
        p=PrivateState(base,rep,dirty); cost=0; disposition='VALID'
        for i,j,delta,mode,symbol,target in steps:
            executed+=1
            r=p.read(j)+delta
            if not 0<=r<=255: disposition='RANGE'; break
            n=p.read(13)
            if n==65535: disposition='OVERFLOW'; break
            c=p.read(12); prob=p.read(8+symbol)
            cost+=(r-target)**2+1+abs(mode-p.read(4+i))+prob+c%4
            if cost>520608: raise ArithmeticError("cost overflow")
            p.write_step({i:r,4+i:mode,8+symbol:min(32,prob+1),12:(3*c+symbol+mode)%65536,13:n+1})
        if disposition=='VALID':
            success+=1
            if winner is None or (cost,ident)<winner[:2]:
                winner=(cost,ident,p.snapshot())
        records.append(dict(id=ident,cost=cost if disposition=='VALID' else None,disposition=disposition,materializations=p.materializations,logical_bytes_copied=56*p.materializations))
        if ident==fallback: fs=disposition
    if winner is None: outcome='NO_RESULT'
    elif q['cancel']: outcome='CANCELLED'
    elif lv!=v: outcome='STALE'
    elif v==MAX_VERSION: outcome='VERSION_OVERFLOW'
    else: outcome='PUBLISHED'
    published=outcome=='PUBLISHED'
    return dict(attempts=len(records),candidates=records,completion='CAP_REACHED' if len(records)<len(order) else 'COMPLETE',
                fallback_status=fs,outcome=outcome,public_state=encode_state(winner[2],v+1) if published else encode_state(live,lv),
                publication_count=int(published),rejected=len(records)-success,steps_executed=executed,steps_reserved=reserved,
                steps_unused_reserved=reserved-executed,successful=success,unprocessed_ids=order[len(records):],
                winner_cost=winner[0] if winner else None,winner_id=winner[1] if winner else None)
