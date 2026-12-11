"""Extend the inherited C02 reference owner for the 1080p edge profile.
Only reference selection changes; publication and selected header are inherited.
No alternative DPB, GPU epoch or product qualification.
"""
from schedule_portfolio import need

VISIBLE=(1920,1080)
INTERNAL=(1920,1088)
FRAME=1920*1088*3//2


def sample_luma(raw):
    need(type(raw) is bytes and len(raw)==FRAME,'wide reference extent')
    # Uniform 16x16 visible-luma grid: 120x68 samples, no padded rows/chroma.
    return b''.join(raw[y*1920:(y+1)*1920:16] for y in range(0,1080,16))


def owner_type(rolling,base,plan_type):
    need(issubclass(rolling,base),'inherited reference owner required')
    class WideReferences(rolling):
        def __init__(self,max_gop=4,*,fixed=False):
            need(type(fixed) is bool and type(max_gop) is int and (max_gop==120 if fixed else 2<=max_gop<=12),'wide GOP bound')
            self.fixed=fixed
            base.__init__(self,INTERNAL)
            self.max_gop=max_gop;self.live_slots=3
            self.last_key=-1;self.active=None;self.failed=False

        def begin(self,index,source,previous,future=None,cut=False,diagnostic_oldest=False):
            try:
                need(not self.failed and self.active is None and index==self.next_index,'ordered picture admission')
                cur=sample_luma(source)
                need((previous is None)==(index==0),'previous source identity')
                old=sample_luma(previous) if previous is not None else None
                ahead=sample_luma(future) if future is not None else None
                def sad(a,b):return sum(abs(x-y) for x,y in zip(a,b,strict=True))
                changed=sad(cur,old) if old is not None else 0
                auto=old is not None and changed>32*len(cur) and (ahead is None or sad(cur,ahead)<changed)
                need(not self.fixed or not cut,'fixed GOP explicit cut')
                auto=auto and not self.fixed
                key=index==0 or cut or auto or index-self.last_key>=self.max_gop
                reason='initial' if index==0 else 'explicit-cut' if cut else 'lookahead-cut' if auto else 'gop-bound' if key else 'sampled-sad'
                if key:plan=plan_type(index,self.generation,True,None,None,None,None,reason,())
                else:
                    live=[(k,s) for k,s in enumerate(self.slots[:self.live_slots]) if s and s[1]==self.generation]
                    need(len(live)==self.live_slots,'valid current generation slots')
                    scores=tuple((k,s[0],sad(cur,sample_luma(s[2]))) for k,s in live)
                    k,refindex,_=min(scores,key=(lambda v:(v[1],v[0])) if diagnostic_oldest else (lambda v:(v[2],-v[1],v[0])))
                    refresh=min(live,key=lambda v:(v[1][0],v[0]))[0]
                    plan=plan_type(index,self.generation,False,k,refindex,refresh,self.slots[k][2],'fixed-oldest-diagnostic' if diagnostic_oldest else reason,scores)
                self.active=plan;return plan
            except BaseException:
                self.failed=True;raise
    return WideReferences


def wide_owner(max_gop=4,*,fixed=False):
    from rolling_refs import RollingReferences,ReferenceChain,Plan
    return owner_type(RollingReferences,ReferenceChain,Plan)(max_gop,fixed=fixed)
