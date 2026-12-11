"""Exact native 32-slot anchor, private Q8 domain; no implicit fallback."""
import ctypes as C
from pathlib import Path
from time import monotonic_ns
from schedule_portfolio import need
from stream_output import digest_file

class Anchor32:
    def __init__(self,native,scans,data,validate,lib):
        from backend import I,L,P
        import dc_wire as dc
        self.n=native;self.scans=scans;self.data=data;self.validate=validate;self.path=Path(lib).resolve(strict=True)
        need(native.qindex==8 and all(len(s)==32 for s in scans.values()),'expanded anchor scope')
        self.lib=C.CDLL(str(self.path));self.lib.d01_anchor32_features.restype=C.c_uint
        need(self.lib.d01_anchor32_features()==1,'expanded AVX2 required')
        self.intra=self.lib.d01_intra_anchor32;self.inter=self.lib.d01_inter_anchor32
        self.intra.argtypes=[I,C.c_void_p,I,P,P,C.POINTER(L),P,C.POINTER(L),C.c_void_p,P]
        self.inter.argtypes=[I,C.c_void_p,C.c_void_p,P,I,P,C.POINTER(L),P,C.POINTER(L),C.c_void_p,P]
        self.intra.restype=self.inter.restype=C.c_int
        self.tables={}
        for n in scans:
            levels=native._small()[0] if n==16 else native.levels[n]
            values=tuple(levels);need(values==tuple(dc.dc(q,n,8) for q in range(-1023,1024)),'expanded anchor DC identity')
            self.tables[n]=(levels,frozenset((r,q) for q,r in enumerate(values,-1023)),C.create_string_buffer(n*n))
        self.pairs=(I*12)();self.choice=I();self.error=L();self.out=(I*31)();self.failed=False;self.busy=False
        self.stats=dict(library_sha256=digest_file(self.path),calls=0,key_anchors=0,inter_anchors=0,saturation=0,wall_ns=0)
    def __call__(self,n,src,pred,pairs,ordinal):
        need(not self.failed and not self.busy,'expanded anchor unavailable')
        self.busy=True;start=monotonic_ns()
        try:
            a=self.n
            need(a.qindex==8 and n in self.tables and len(src)==n*n and type(ordinal) is int and 0<=ordinal<a.max_frames*a.blocks_per_frame,'expanded anchor identity')
            levels,valid,rec=self.tables[n];basis,norm=self.data[n];self.choice.value=-2048;self.error.value=-1
            if pairs is None:
                need(type(pred) is int and 0<=pred<=255,'expanded intra anchor')
                need(self.intra(n,bytes(src),pred,levels,basis,norm,C.byref(self.choice),C.byref(self.error),rec,self.out)==0,'expanded native intra')
                q=self.choice.value;self.stats['key_anchors']+=1
            else:
                need(type(pairs) is set and 1<=len(pairs)<=6 and len(pred)==n*n,'expanded inter anchor')
                ps=sorted(pairs)
                for i,p in enumerate(ps):
                    need(type(p) is tuple and len(p)==2 and all(type(x) is int for x in p) and p in valid,'expanded pair identity')
                    self.pairs[2*i],self.pairs[2*i+1]=p
                need(self.inter(n,bytes(src),bytes(pred),self.pairs,len(ps),basis,norm,C.byref(self.choice),C.byref(self.error),rec,self.out)==0,'expanded native inter')
                need(0<=self.choice.value<len(ps),'expanded inter choice')
                q=ps[self.choice.value][1];self.stats['inter_anchors']+=1
            need(-1023<=q<=1023 and 0<=self.error.value<=n*n*65025,'expanded anchor result')
            full=[0]*min(n,32)**2;full[0]=q
            for p,v in zip(self.scans[n][1:],self.out):full[p]=v
            self.validate(full,n)
            self.stats['saturation']+=sum(abs(v)==255 for v in self.out);self.stats['calls']+=1
            return self.error.value,q,list(rec.raw),full
        except BaseException:self.failed=True;raise
        finally:self.busy=False;self.stats['wall_ns']+=monotonic_ns()-start
    def finish(self):
        s=self.stats;need(not self.failed and not self.busy and s['calls']==s['key_anchors']+s['inter_anchors']>0 and digest_file(self.path)==s['library_sha256'],'expanded anchor completion')
        return dict(s)
