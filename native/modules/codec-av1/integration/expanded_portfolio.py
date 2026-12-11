"""Two-ticket expanded32 residual portfolio alternatives; no wire ABI changes."""
from contextlib import contextmanager
from unittest.mock import patch
from schedule_portfolio import need
from stream_output import digest_file

MODES=('mid16','strong12','soft')
def vectors(full,n,q,scan,mode):
    need(mode in MODES and n in (16,32,64) and type(full) is list and len(full)==min(n,32)**2 and len(scan)==32 and full[0]==q,'expanded portfolio scope')
    anchor=[0]*len(full);anchor[0]=q
    mid=anchor.copy()
    if mode=='mid16':
        for p in scan[1:16]:mid[p]=full[p]
    elif mode=='strong12':
        # Rank by magnitude, with scan-order tie break. Preserve original
        # coefficient values and positions, never create a new nonzero.
        keep=sorted(range(1,32),key=lambda i:(-abs(full[scan[i]]),i))[:12]
        for i in keep:mid[scan[i]]=full[scan[i]]
    else:
        # Soft threshold at one eighth of the largest AC. Keeps a denser
        # low-rate alternative without increasing any coefficient magnitude.
        threshold=max(1,max(abs(full[p]) for p in scan[1:])//8)
        for p in scan[1:]:
            v=full[p];mid[p]=max(0,abs(v)-threshold)*(1 if v>=0 else -1)
    out=[]
    for v in (mid,full):
        if v!=anchor and v not in out:out.append(v)
    return anchor,out

@contextmanager
def portfolio_scope(native,encoder,mode):
    need(native.qindex==8 and mode in MODES,'expanded portfolio Q8')
    ap=encoder.__globals__;ac=ap['ac'];scans={n:tuple(ac.scan_for(n)) for n in (16,32,64)}
    need(all(len(s)==32 for s in scans.values()),'expanded portfolio scan')
    stats=dict(mode=mode,calls=0,tickets=0,changed=0,formal_authority=False)
    def choose(full,n,q):
        ac.validate_coeff(full,n)
        anchor,vs=vectors(full,n,q,scans[n],mode)
        short=anchor.copy()
        for p in scans[n][:5]:short[p]=full[p]
        old=[]
        for v in (short,full):
            if v!=anchor and v not in old:old.append(v)
        for v in vs:ac.validate_coeff(v,n)
        stats['calls']+=1;stats['tickets']+=len(vs);stats['changed']+=int(vs!=old)
        return anchor,vs
    with patch.dict(ap,{'d01_portfolio':choose}):
        yield stats
        need(stats['calls']>0 and stats['changed']>0 and 0<stats['tickets']<=2*stats['calls'],'expanded portfolio coverage')
