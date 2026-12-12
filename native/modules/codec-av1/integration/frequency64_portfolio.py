"""Explicit 64-frequency research portfolio; retain two-ticket ABI."""
from contextlib import contextmanager
from unittest.mock import patch
from schedule_portfolio import need

def vectors(full,n,q,scan):
    need(n in (16,32,64) and type(full) is list and len(full)==min(n,32)**2 and len(scan)==64 and full[0]==q,'frequency64 domain')
    dc=[0]*len(full);dc[0]=q
    v=dc.copy()
    for j in sorted(range(1,64),key=lambda j:(-abs(full[scan[j]]),j))[:20]:
        v[scan[j]]=full[scan[j]]
    out=[]
    for a in (v,full):
        if a!=dc and a not in out:out.append(a)
    return dc,out

@contextmanager
def portfolio_scope(native,encoder,mode):
    need(native.qindex==8 and mode=='strong20','frequency64 scope')
    ap=encoder.__globals__;ac=ap['ac'];scans={n:tuple(ac.scan_for(n)) for n in (16,32,64)}
    stats=dict(mode=mode,calls=0,tickets=0,high_frequency=0,formal_authority=False)
    def choose(full,n,q):
        ac.validate_coeff(full,n);dc,vs=vectors(full,n,q,scans[n])
        for v in vs:ac.validate_coeff(v,n)
        stats['calls']+=1;stats['tickets']+=len(vs);stats['high_frequency']+=sum(any(v[p] for p in scans[n][32:]) for v in vs)
        return dc,vs
    with patch.dict(ap,{'d01_portfolio':choose}):
        yield stats
        need(stats['calls']>0 and 0<stats['high_frequency']<=stats['tickets']<=2*stats['calls'],'frequency64 coverage')
