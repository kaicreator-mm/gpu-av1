"""Single-owner ordered selected syntax on existing fixed-GOP native entropy.

One frame credit, no additional payload queue or per-symbol dispatch.
The codec already owns the selected rows; hold only existing SB list
references until the inherited synchronous native tile consumer retires.
"""
from contextlib import contextmanager
from itertools import chain
from unittest.mock import patch
from time import perf_counter_ns
from schedule_portfolio import need

class OrderedSyntax:
    def __init__(self,commit,entropy,frames):
        need(type(frames) is int and 2<=frames<=120,"GOP syntax extent")
        self.commit_original=commit;self.entropy_original=entropy
        self.frames=frames;self.frame=0;self.sb=0;self.count=0
        self.selected=[];self.failed=False;self.consuming=False
        self.stats=dict(frames=0,committed_sb=0,symbols=0,peak_frame_symbols=0,peak_sb_lists=0,guard_ns=0)
    def cap(self):return 4*(901 if self.frame else 864)+1
    def commit(self,t):
        start=perf_counter_ns()
        try:
            need(not self.failed and not self.consuming and self.frame<self.frames and self.sb<510,"syntax frame credit")
            need(t.g==(1920,1088) and t.index==self.frame and (t.bx,t.by)==(self.sb%30,self.sb//30),"syntax commit order")
            rows=t.rows;count=len(rows)
            need(type(rows) is list and 0<count<=self.cap() and self.count+count<=510*self.cap(),"syntax bounded extent")
            first=rows[0][0]
            need(first["field"]=="partition" and first["frame"]==self.frame and (first["x"],first["y"])==(2*t.bx,2*t.by),"syntax selected SB identity")
            self.commit_original(t)
            self.selected.append(rows);self.count+=count;self.sb+=1
            self.stats["committed_sb"]+=1
            self.stats["peak_frame_symbols"]=max(self.stats["peak_frame_symbols"],self.count)
            self.stats["peak_sb_lists"]=max(self.stats["peak_sb_lists"],len(self.selected))
        except BaseException:self.failed=True;raise
        finally:self.stats["guard_ns"]+=perf_counter_ns()-start
    def encode(self,rows,geometry=(192,256),motion=False,partition=False,partition_inter=False,partition_motion=False,tx_select=False,restoration=None,intra_tx=False):
        start=perf_counter_ns()
        try:
            need(not self.failed and not self.consuming and self.frame<self.frames and self.sb==510,"syntax consumer credit")
            need(geometry==(1920,1088) and partition is True and motion is False and not tx_select and restoration is None and not intra_tx
                 and partition_inter is bool(self.frame) and partition_motion is partition_inter,"syntax fixed GOP profile")
            need(type(rows) is list and len(rows)==self.count and all(a is b for a,b in zip(chain.from_iterable(self.selected),rows,strict=True)),"selected syntax identity/order")
            self.consuming=True
            self.stats["guard_ns"]+=perf_counter_ns()-start
            result=self.entropy_original(rows,geometry,motion,partition,partition_inter,partition_motion,tx_select,restoration,intra_tx)
            start=perf_counter_ns()
            # Retire only after native range coder and ledger succeeded.
            self.stats["frames"]+=1;self.stats["symbols"]+=self.count
            self.frame+=1;self.sb=0;self.count=0;self.selected.clear();self.consuming=False
            self.stats["guard_ns"]+=perf_counter_ns()-start
            return result
        except BaseException:self.failed=True;raise
    def finish(self):
        need(not self.failed and not self.consuming and self.frame==self.frames and self.sb==self.count==0 and not self.selected
             and self.stats["committed_sb"]==510*self.frames,"syntax session retirement")
        return dict(self.stats,frame_credit=1,scope="synchronous CPU native tile consumer; existing selected syntax references, no extra payload queue")

@contextmanager
def ordered_scope(encoder,provider,frames):
    ap=encoder.__globals__;ac=ap["ac"]
    # Provider is the inherited native entropy session, not an independent coder.
    from persistent_entropy import NativeEntropy
    need(isinstance(provider,NativeEntropy) and provider.ac is ac and ac.entropy==provider.encode,"native entropy ownership")
    trial=ap["Trial"];gate=OrderedSyntax(trial.commit,provider.encode,frames)
    def commit(t):return gate.commit(t)
    with patch.object(trial,"commit",commit),patch.object(ac,"entropy",gate.encode):
        yield gate
