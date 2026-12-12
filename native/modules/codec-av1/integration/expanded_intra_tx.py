"""Isolated Q8/expanded32 intra depth adapter.

Keep the existing causal TX32 child prediction and normative depth CDFs.
GPU scoring is synchronous per dependent transform, rather than treating
children as independent requests. No change to shared partition source.
"""
from contextlib import contextmanager
from unittest.mock import patch
from schedule_portfolio import need
from expanded_portfolio import vectors

@contextmanager
def intra_depth_scope(native,encoder,score):
    import intra_tx
    ap=encoder.__globals__;ac=ap['ac']
    need(native.qindex==8 and all(len(ac.scan_for(n))==32 for n in (16,32,64)),'intra depth expanded scope')
    class SelectedPartition:
        def __getattr__(self,k):return ap[k]
    original=ap['prepare_candidates'];child=intra_tx.candidate
    stats=dict(candidates=0,child_trials=0,child_transforms=0,by_size={16:0,32:0,64:0})
    def prepare(*a,**kw):
        r=original(*a,**kw);n=r['n']
        # Full is last in legacy ordered portfolio (or DC if no AC).
        full=r['vectors'][-1] if r['vectors'] else r['anchor']
        dc,vs=vectors(full,n,r['q'],r['scan'],'strong12')
        need(dc==r['anchor'],'intra depth DC identity')
        for v in vs:ac.validate_coeff(v,n)
        r['vectors']=vs;stats['candidates']+=1;stats['by_size'][n]+=1
        return r
    def candidate(*a,**kw):
        r=child(*a,**kw)
        need(len(r['subparts'])==4 and len(r['subcontexts'])==4,'intra depth child result')
        stats['child_trials']+=1;stats['child_transforms']+=4
        return r
    with patch.object(intra_tx,'ap',SelectedPartition()),patch.object(intra_tx,'candidate',candidate),patch.dict(ap,{'prepare_candidates':prepare}),patch.object(native,'score_candidates',score,create=True):
        yield stats
        need(stats['candidates']==sum(stats['by_size'].values()) and stats['child_transforms']==4*stats['child_trials']>0,'intra depth coverage')
