"""GOP-level feedback controller for the restricted qctx3 codec.

Actual encoded bits drive the next group; no assumption of monotone RD and
no promise of an exact bitrate. Hard packet/decoder limits remain separate.
"""
from fractions import Fraction
QINDEXES=(128,144,160,176,192,208,224,240)
def check(q):
    if type(q) is not int or q not in QINDEXES:raise ValueError("unsupported qindex (128..240 step16)")
    return q
class RateControl:
    def __init__(self,target_bps,initial=128):
        if type(target_bps) is not int or target_bps<=0:raise ValueError("target bitrate")
        self.target=target_bps;self.q=check(initial);self.frames=0;self.bits=0
    def update(self,bits,frames):
        if type(bits) is not int or bits<=0 or type(frames) is not int or frames<=0:raise ValueError("actual GOP accounting")
        q=self.q;self.frames+=frames;self.bits+=bits
        wanted=Fraction(self.target*frames,30);debt=Fraction(self.bits)-Fraction(self.target*self.frames,30)
        # A bounded cumulative correction; avoid an unstable large single step.
        ratio=(bits+max(-wanted/2,min(wanted/2,debt/4)))/wanted
        step=1 if ratio>Fraction(11,10) else -1 if ratio<Fraction(9,10) else 0
        self.q=QINDEXES[max(0,min(len(QINDEXES)-1,QINDEXES.index(q)+step))]
        return dict(qindex=q,next_qindex=self.q,actual_bits=bits,target_bits=str(wanted),
            cumulative_bits=self.bits,cumulative_frames=self.frames,debt_bits=str(debt))
