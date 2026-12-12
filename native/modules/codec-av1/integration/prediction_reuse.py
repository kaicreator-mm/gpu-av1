"""Reuse exact prepared motion predictions within one existing RD region.
No motion search, candidate, scoring, entropy, or commit policy changes.
"""
from threading import get_ident
from unittest.mock import patch
from stream_output import need


class PredictionReuse:
    def __init__(self):
        self.owner=get_ident();self.failed=False;self.closed=False
        self.regions=0;self.integer=0;self.subpel=0;self.peak=0

    def check(self):
        need(get_ident()==self.owner and not self.failed and not self.closed,'prediction reuse unavailable')

    def frame(self,graph,native,reference):
        self.check()
        need(native.geometry==(640,384) and type(reference) is bytes and len(reference)==368640,'prediction frame scope')
        return FramePredictionGraph(self,graph,native,reference)

    def finish(self):
        self.check();self.closed=True
        return dict(regions=self.regions,integer_hits=self.integer,subpel_hits=self.subpel,
                    peak_entries=self.peak,scope='exact prepared prediction bytes; no candidate pruning')


class FramePredictionGraph:
    def __init__(self,session,graph,native,reference):
        self.session=session;self.graph=graph;self.native=native;self.reference=reference

    def portfolio_factory(self,original):
        frame=self
        class BoundPortfolio(original):
            def __init__(self,bridge,cubin,q,ap,ac,resident=None,source=None,reference=None):
                need(type(reference) is bytes and reference==frame.reference,'prediction reference binding')
                super().__init__(bridge,cubin,q,ap,ac,resident=resident,source=source,reference=reference)
                self._d01_prediction_ref=reference
        return BoundPortfolio

    def execute(self,portfolio,x,y,size,blocks,select,commit,**kw):
        s=self.session;s.check()
        try:
            need(size in (32,64) and type(x) is int and type(y) is int and
                 len(blocks)==len(portfolio.vectors) and 1<=len(blocks)<=4,'prediction region scope')
            ref=portfolio._d01_prediction_ref
            need(type(ref) is bytes and ref==self.reference,'prediction reference drift')
            values={}
            for vector,(src,pred) in zip(portfolio.vectors,blocks):
                need(type(vector) in (tuple,list) and len(vector)==2 and all(type(v) is int for v in vector),'prediction motion vector')
                vector=tuple(vector);off=0
                for p,n in enumerate((size,size//2,size//2)):
                    end=off+n*n;key=(p,vector)
                    need(key not in values and type(pred) is bytes and len(pred)>=end,'prediction block binding')
                    values[key]=pred[off:end];off=end
                need(len(src)==len(pred)==off,'prediction packed extent')
            need((0,(0,0)) in values,'ZERO prediction absent')
            hits=[0,0];selected=False
            def get(r,g,p,v,subpel):
                need(r is ref and g==(640,384) and type(p) is int and p in (0,1,2),'prediction reference/plane identity')
                k=(p,tuple(v));need(k in values,'unprepared motion prediction')
                need(bool(any(z%16 for z in k[1]))==subpel,'prediction interpolation route')
                hits[int(subpel)]+=1
                return list(values[k])
            def integer(r,g,p,px,py,n,vector=(0,0)):
                scale=32 if p==0 else 16
                need((px,py,n)==(x*scale,y*scale,size if p==0 else size//2),'prediction integer geometry')
                return get(r,g,p,vector,False)
            def fractional(r,g,p,rx,ry,sz,vector,visible_height=None):
                need((rx,ry,sz)==(x,y,size) and visible_height is None,'prediction subpel geometry')
                return get(r,g,p,vector,True)
            def choose():
                nonlocal selected
                need(not selected,'prediction select replay');selected=True
                with patch.object(portfolio.ap,'reference_prediction',integer),patch.object(self.native,'predict_partition',fractional):
                    return select()
            result=self.graph.execute(portfolio,x,y,size,blocks,choose,commit,**kw)
            need(selected and sum(hits)>0,'prediction work missing')
            s.regions+=1;s.integer+=hits[0];s.subpel+=hits[1];s.peak=max(s.peak,len(values))
            return result
        except BaseException:
            s.failed=True;raise
