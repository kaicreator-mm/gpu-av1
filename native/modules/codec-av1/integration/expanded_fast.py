"""Bounded lossy inter work reduction; key path unchanged."""
from contextlib import contextmanager
from unittest.mock import patch
from schedule_portfolio import need
from expanded_portfolio import vectors

def single_ticket(full,n,q,scan):
    dc,vs=vectors(full,n,q,scan,'strong12')
    # Retain the magnitude-selective sparse alternative, or the only
    # available AC vector. Zero/DC candidates remain in the caller.
    return dc,vs[:1]

@contextmanager
def fast_scope(native,encoder,*,single=True):
    need(native.qindex==8 and native.motion_trials is True and type(single) is bool,'fast inter scope')
    ap=encoder.__globals__;ac=ap['ac'];old=ap['d01_portfolio']
    scan={n:tuple(ac.scan_for(n)) for n in (16,32,64)}
    motion=dict(leaves=0,full_vectors=0,distinct_vectors=0,evaluated_vectors=0,nonzero_evaluated=0)
    stats=dict(calls=0,original_tickets=0,retained_tickets=0,motion=motion,single=single,formal_authority=False)
    def choose(full,n,q):
        anchor,vs=old(full,n,q)
        a,b=single_ticket(full,n,q,scan[n]) if single else (anchor,vs)
        need(a==anchor and b==vs[:len(b)] and len(b)<=len(vs),'fast candidate identity')
        stats['calls']+=1;stats['original_tickets']+=len(vs);stats['retained_tickets']+=len(b)
        return a,b
    with patch.object(native,'motion_search_stats',motion,create=True),patch.dict(ap,{'d01_portfolio':choose}):
        yield stats
        need(motion['leaves']>0 and motion['full_vectors']>=motion['distinct_vectors']>=motion['evaluated_vectors']>=motion['leaves'] and motion['nonzero_evaluated']==motion['evaluated_vectors']-motion['leaves'],'fast motion accounting')
        need(stats['calls']==3*motion['evaluated_vectors'] and 0<stats['retained_tickets']<=stats['original_tickets']<=2*stats['calls'],'fast residual accounting')
        if single:need(stats['retained_tickets']<=stats['calls'],'fast single ticket')
