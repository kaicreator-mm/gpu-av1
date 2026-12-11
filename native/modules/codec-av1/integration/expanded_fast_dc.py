"""Inter-only low-error DC early exit, measured against existing fast route."""
from contextlib import contextmanager
from unittest.mock import patch
from schedule_portfolio import need

MSE=36

def eligible(n,sse):
    need(type(n) is int and n in (16,32,64) and type(sse) is int and 0<=sse<=n*n*65025,'fast DC domain')
    return sse<=n*n*MSE

@contextmanager
def dc_scope(native,encoder,*,frame_index):
    need(native.qindex==8 and native.motion_trials is True and type(frame_index) is int and frame_index>0,'fast DC scope')
    ap=encoder.__globals__;old=ap['prepare_candidates']
    stats=dict(calls=0,eligible=0,original_tickets=0,removed_tickets=0,retained_tickets=0,threshold_mse=MSE,formal_authority=False)
    def prepare(provider,src,pred,n,p,x,y,index,ordinal,prof,rd_zero=False):
        need(provider is native and index==frame_index and rd_zero and type(pred) is not int,'fast DC frame identity')
        a=old(provider,src,pred,n,p,x,y,index,ordinal,prof,rd_zero)
        need(a['n']==n and a['index']==index and len(a['vectors'])<=1 and a['base']['sse']==a['err'],'fast DC prepared identity')
        count=len(a['vectors']);stats['calls']+=1;stats['original_tickets']+=count
        if eligible(n,a['err']):
            stats['eligible']+=1;stats['removed_tickets']+=count;a['vectors']=[]
        stats['retained_tickets']+=len(a['vectors'])
        return a
    with patch.dict(ap,{'prepare_candidates':prepare}):
        yield stats
        need(0<stats['calls'] and stats['eligible']<=stats['calls'] and stats['original_tickets']<=stats['calls'] and stats['removed_tickets']<=stats['eligible'] and stats['original_tickets']==stats['removed_tickets']+stats['retained_tickets'],'fast DC accounting')
