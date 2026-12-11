"""Explicit fixed-Q8 key-only candidate. No retry or Q change."""
from math import isfinite
from schedule_portfolio import need

def check_key_rd(scale,qindex,gop,inter_scale=1):
    need(type(inter_scale) is int and (inter_scale==1 or inter_scale==64 and scale==64),'Q8 inter RD scope')
    need(type(scale) is int and (scale==1 or scale==64 and qindex==8 and gop==120),'Q8 key RD scope')

class KeyRD:
    def __init__(self,native,scale,encoder,inter_scale=1):
        check_key_rd(scale,native.qindex,120,inter_scale)
        need(scale==64 and isfinite(native.rd_lambda) and native.rd_lambda>0,'Q8 key RD base')
        self.native=native;self.scale=scale;self.inter_scale=inter_scale;self.encoder=encoder;self.base=native.rd_lambda
        self.calls=0;self.keys=0;self.failed=False
    def __call__(self,raw,index,provider,*args,**kwargs):
        n=self.native
        need(not self.failed and index==self.calls and n.qindex==8 and n.rd_lambda==self.base and provider.rd_lambda==self.base,'Q8 key RD sequence')
        key=index==0
        need((kwargs.get('reference') is None)==key,'Q8 key RD frame type')
        n.rd_lambda=self.base*(self.scale if key else self.inter_scale)
        try:
            need(provider.rd_lambda==n.rd_lambda,'Q8 key RD provider binding')
            out=self.encoder(raw,index,provider,*args,**kwargs)
            need(n.qindex==8 and n.rd_lambda==self.base*(self.scale if key else self.inter_scale),'Q8 key RD drift')
            self.calls+=1;self.keys+=int(key)
            return out
        except BaseException:self.failed=True;raise
        finally:n.rd_lambda=self.base
    def finish(self,frames):
        need(not self.failed and self.calls==frames and self.keys==1 and self.native.rd_lambda==self.base,'Q8 key RD completion')
        return dict(frames=frames,key_frames=1,inter_frames=frames-1,base_lambda=self.base,key_lambda=self.base*self.scale,scale=self.scale,inter_scale=self.inter_scale,inter_lambda=self.base*self.inter_scale,qindex=8)
