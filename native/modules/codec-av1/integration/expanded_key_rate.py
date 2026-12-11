"""Bounded causal superblock rate feedback for Q8 expanded key pictures.

Static-CDF bit estimates guide allocation, but never certify packet length.
No retry, quantizer change, coefficient domain change or timing-cap bypass.
"""
from contextlib import contextmanager
from math import isfinite,isqrt
from unittest.mock import patch
from schedule_portfolio import need

WIDTH=1920
HEIGHT=1088
BLOCKS=510
TARGET_BITS=46000*8
MIN_SCALE=128
MAX_SCALE=4096
INITIAL_SCALE=768

def weights(y,reference=None):
    need(type(y) is bytes and len(y)==WIDTH*HEIGHT,'key rate luma extent')
    need(reference is None or type(reference) is bytes and len(reference)==len(y),'rate reference luma extent')
    w=[]
    for by in range(17):
        for bx in range(30):
            x=64*bx;z=64*by
            samples=[y[(z+j)*WIDTH+x+i] for j in range(0,64,8) for i in range(0,64,8)]
            # Deterministic bounded texture proxy; never changes source pixels.
            activity=sum(abs(samples[j]-samples[j-1]) for j in range(64) if j%8)+sum(abs(samples[j]-samples[j-8]) for j in range(8,64))
            texture=activity*16//112
            if reference is not None:
                temporal=sum(abs(y[(z+j)*WIDTH+x+i]-reference[(z+j)*WIDTH+x+i]) for j in range(0,64,8) for i in range(0,64,8))
                texture+=temporal*16//64
            w.append(16+isqrt(texture))
    need(len(w)==BLOCKS and min(w)>=16,'key rate weights')
    return tuple(w)

class Feedback:
    def __init__(self,weight,*,target=TARGET_BITS,initial_scale=INITIAL_SCALE,min_scale=MIN_SCALE):
        need(type(weight) is tuple and len(weight)==BLOCKS and all(type(v) is int and 16<=v<=107 for v in weight),'key rate weight domain')
        need(type(target) is int and 320000<=target<=TARGET_BITS,'key rate target')
        need(type(initial_scale) is int and MIN_SCALE<=initial_scale<=MAX_SCALE and initial_scale%16==0,'rate initial scale')
        need(type(min_scale) is int and min_scale in (16,32,64,128) and min_scale<=initial_scale,'rate minimum scope')
        self.min_scale=min_scale;self.initial_scale=initial_scale;self.weights=weight;self.total=sum(weight);self.target=target
        self.i=0;self.used=0.;self.done_weight=0;self.pending=None;self.scales=[]
        self.min_bits=float('inf');self.max_bits=0.;self.failed=False
    def choose(self,i):
        need(not self.failed and self.pending is None and i==self.i<BLOCKS,'key rate order')
        # Regularize the early estimates with a 12-SB equivalent prior.
        # Control remaining budget as well as historical prefix error.
        nominal=self.target*self.done_weight/self.total
        prior=self.target*12/BLOCKS
        ratio=(self.used+prior)/(nominal+prior)
        remaining=(self.target-self.used)/max(1.,self.target-nominal)
        pressure=max(ratio,1/max(.18,remaining))
        raw=self.initial_scale*pressure**2
        scale=max(self.min_scale,min(MAX_SCALE,int(raw/16+.5)*16))
        self.pending=scale;return scale
    def commit(self,i,bits):
        need(not self.failed and self.pending is not None and i==self.i and type(bits) in (float,int) and isfinite(bits) and 0<bits<=100000,'key rate commit')
        self.used+=bits;self.done_weight+=self.weights[i];self.scales.append(self.pending)
        self.min_bits=min(self.min_bits,bits);self.max_bits=max(self.max_bits,bits)
        self.pending=None;self.i+=1
    def finish(self):
        need(not self.failed and self.i==BLOCKS and self.pending is None and self.done_weight==self.total,'key rate completion')
        return dict(policy='causal_texture_budget_v1',target_bits=self.target,initial_scale=self.initial_scale,min_scale=self.min_scale,estimated_bits=self.used,weights_sha256=__import__('schedule_portfolio').digest(list(self.weights)),superblocks=self.i,scale_min=min(self.scales),scale_max=max(self.scales),scale_sum=sum(self.scales),scales=self.scales,min_block_bits=self.min_bits,max_block_bits=self.max_bits,formal_authority=False)

@contextmanager
def feedback_scope(native,encoder,raw,*,frame_index=0,reference=None,initial_scale=INITIAL_SCALE,target=TARGET_BITS,min_scale=MIN_SCALE):
    need(native.qindex==8 and isfinite(native.rd_lambda) and native.rd_lambda>0 and type(raw) is bytes and len(raw)==WIDTH*HEIGHT*3//2,'key rate scope')
    need(type(frame_index) is int and frame_index>=0 and ((frame_index==0 and reference is None) or (frame_index>0 and type(reference) is bytes and len(reference)==len(raw))),'rate frame binding')
    ap=encoder.__globals__;choose=ap['choose_sb'];base=native.rd_lambda
    ref=reference
    controller=Feedback(weights(raw[:WIDTH*HEIGHT],None if ref is None else ref[:WIDTH*HEIGHT]),target=target,initial_scale=initial_scale,min_scale=min_scale)
    def selected(src,out,cells,g,bx,by,index,provider,reference=None,*args,**kwargs):
        i=by*30+bx
        need(provider is native and reference is ref and index==frame_index and g==(WIDTH,HEIGHT) and native.rd_lambda==base,'key rate superblock binding')
        scale=controller.choose(i);native.rd_lambda=base*scale
        try:
            t,costs=choose(src,out,cells,g,bx,by,index,provider,reference,*args,**kwargs)
            winner=min(costs)
            need(len(winner)==4 and winner[1]>0 and winner[2]==t.sse,'key rate selected cost')
            controller.commit(i,winner[1])
            return t,costs
        except BaseException:controller.failed=True;raise
        finally:native.rd_lambda=base
    with patch.dict(ap,{'choose_sb':selected}):
        yield controller
