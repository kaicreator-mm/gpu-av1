"""Inter-only distortion-gated partition search; unchanged wire syntax."""
from contextlib import contextmanager
from unittest.mock import patch
from schedule_portfolio import need

MSE=100

def accept_unsplit(planes,threshold=MSE):
    need(type(threshold) is int and threshold==MSE and len(planes)==3,'fast partition threshold')
    for p,z in enumerate(planes):
        n=64 if p==0 else 32
        need(z['plane']==p and z['size']==n and type(z['sse']) is int and 0<=z['sse']<=n*n*65025,'fast partition plane')
    return all(z['sse']<=z['size']**2*threshold for z in planes)

@contextmanager
def partition_scope(native,encoder,*,frame_index):
    need(native.qindex==8 and native.motion_trials is True and type(frame_index) is int and frame_index>0,'fast partition scope')
    ap=encoder.__globals__;Trial=ap['Trial'];leaf=ap['leaf'];rate=ap['rate']
    stats=dict(superblocks=0,partial=0,pruned=0,split_trials=0,selected_split=0,avoided_leaf_trials=0,threshold_mse=MSE,formal_authority=False)
    def choose(src,out,cells,g,bx,by,index,provider,reference=None,rd_zero=False,search_raw=None,radius=16,half=False,tx_select=False,intra_tx=False,visible_height=None):
        need(provider is native and native.geometry==g==(1920,1088) and index==frame_index and reference is not None and search_raw is not None and half and rd_zero and not(tx_select or intra_tx) and visible_height==1080,'fast partition identity')
        need(by*30+bx==stats['superblocks'],'fast partition order')
        x,y=2*bx,2*by;partial=(by+1)*64>visible_height
        t=Trial(out,cells,g,bx,by,index,visible_height);t.partition(x,y,64,0)
        leaf(t,src,native,x,y,64,reference,rd_zero,search_raw,radius,half,tx_select,intra_tx)
        bits=rate(t.rows);cost=(t.sse+native.rd_lambda*bits,bits,t.sse,0)
        need(len(t.leaves)==1,'fast partition parent')
        stats['superblocks']+=1
        if partial or accept_unsplit(t.leaves[0]['planes']):
            stats['partial' if partial else 'pruned']+=1
            if not partial:stats['avoided_leaf_trials']+=4
            return t,(cost,)
        u=Trial(out,cells,g,bx,by,index,visible_height);u.partition(x,y,64,3)
        for j in range(2):
            for i in range(2):
                u.partition(x+i,y+j,32,0)
                leaf(u,src,native,x+i,y+j,32,reference,rd_zero,search_raw,radius,half,tx_select,intra_tx)
        bits=rate(u.rows);other=(u.sse+native.rd_lambda*bits,bits,u.sse,1)
        stats['split_trials']+=1
        if other<cost:stats['selected_split']+=1;return u,(cost,other)
        return t,(cost,other)
    with patch.dict(ap,{'choose_sb':choose}):
        yield stats
        need(stats['superblocks']==510 and stats['partial']==30 and stats['pruned']+stats['split_trials']==480 and stats['avoided_leaf_trials']==4*stats['pruned'] and 0<=stats['selected_split']<=stats['split_trials'],'fast partition accounting')
