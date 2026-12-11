"""Bounded byte-domain anchor adapter; reuse selected native projection ABI."""
import ctypes as C
from contextlib import contextmanager
from time import monotonic_ns
from schedule_portfolio import need
from backend import I,L,P

class Anchor:
    def __init__(self,native,ac):
        import dc_wire as dc
        self.native=native;self.ac=ac;self.q=native.qindex
        self.tables={}
        for n in (16,32,64):
            levels=native._small()[0] if n==16 else native.levels[n]
            basis,norm=native._small()[1] if n==16 else native.basis[n]
            # Bind all 2047 exact DC levels to the actual selected Q before
            # execution. Per-trial membership checks use this immutable table.
            values=tuple(levels)
            need(values==tuple(dc.dc(q,n,self.q) for q in range(-1023,1024)),'anchor level identity')
            pairs=frozenset((r,q) for q,r in enumerate(values,-1023))
            self.tables[n]=(levels,basis,norm,pairs,tuple(ac.scan_for(n)),C.create_string_buffer(n*n))
        suffix=native.projection_suffix
        self.inter=getattr(native.lib,'inter_anchor'+suffix)
        self.inter.argtypes=[I,C.c_void_p,C.c_void_p,P,I,P,C.POINTER(L),P,C.POINTER(L),C.c_void_p,P];self.inter.restype=C.c_int
        self.intra=getattr(native.lib,'intra_anchor'+suffix)
        self.intra.argtypes=[I,C.c_void_p,I,P,P,C.POINTER(L),P,C.POINTER(L),C.c_void_p,P];self.intra.restype=C.c_int
        self.pairs=(I*12)();self.out=(I*15)();self.choice=I();self.err=L()
        self.failed=False;self.busy=False
        self.stats=dict(qindex=self.q,projection=native.hw_projection_variant.id,calls=0,intra_calls=0,inter_calls=0,wall_ns=0)
    def __call__(self,n,src,pred,candidates,ordinal):
        need(not self.failed and not self.busy,'anchor session unavailable')
        self.busy=True;start=monotonic_ns()
        try:
            a=self.native
            need(a.qindex==self.q and type(n) is int and n in self.tables and type(src) is bytes and len(src)==n*n and type(ordinal) is int and 0<=ordinal<a.max_frames*a.blocks_per_frame,'anchor input identity')
            levels,basis,norm,valid,scan,rec=self.tables[n]
            self.choice.value=-2048;self.err.value=-1
            if type(pred) is int:
                need(0<=pred<=255 and candidates is None,'anchor intra scope')
                need(self.intra(n,src,pred,levels,basis,norm,C.byref(self.choice),C.byref(self.err),rec,self.out)==0,'native intra anchor')
                q=self.choice.value;self.stats['intra_calls']+=1
            else:
                need(type(pred) is bytes and len(pred)==n*n and type(candidates) is set and 1<=len(candidates)<=6,'anchor inter scope')
                pairs=sorted(candidates)
                for i,pair in enumerate(pairs):
                    need(type(pair) is tuple and len(pair)==2 and all(type(x) is int for x in pair) and pair in valid,'anchor inter level')
                    self.pairs[2*i],self.pairs[2*i+1]=pair
                need(self.inter(n,src,pred,self.pairs,len(pairs),basis,norm,C.byref(self.choice),C.byref(self.err),rec,self.out)==0,'native inter anchor')
                need(0<=self.choice.value<len(pairs),'anchor inter choice')
                q=pairs[self.choice.value][1];self.stats['inter_calls']+=1
            need(-1023<=q<=1023 and 0<=self.err.value<=n*n*65025,'anchor result domain')
            full=[0]*min(n,32)**2;full[0]=q
            for pos,v in zip(scan[1:],self.out):full[pos]=v
            self.ac.validate_coeff(full,n)
            a.calls['dc']+=1;a.calls['projections']+=1;self.stats['calls']+=1
            # rec.raw copies immutable bytes before shared scratch is reused.
            return self.err.value,q,rec.raw,full
        except BaseException:self.failed=True;raise
        finally:self.busy=False;self.stats['wall_ns']+=monotonic_ns()-start
    def finish(self):
        s=self.stats
        need(not self.failed and not self.busy and s['calls']==s['intra_calls']+s['inter_calls']>0,'anchor accounting')
        return dict(s)

@contextmanager
def anchor_scope(enabled,native,encoder):
    if not enabled:yield None;return
    need(native.d01_byte_pixels is True,'anchor requires byte pixels')
    from unittest.mock import patch
    a=Anchor(native,encoder.__globals__['ac'])
    with patch.object(native,'adaptive_anchor',a):
        yield a
