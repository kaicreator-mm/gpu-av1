"""Opt-in bounded GOP trial selection. Actual packet bits, not estimated RD.

At most three distinct QIndex trials per closed GOP. Prior debt is spread over
remaining frames; choose the closest actually observed group size, with lower
QIndex as deterministic tie-break. No monotonic rate assumption or target promise.
"""
from fractions import Fraction
from rate_control import QINDEXES,check

MAX_TRIALS=3

def need(ok,msg):
    if not ok:raise ValueError(msg)

class BoundedSearch:
    def __init__(self,target_bps,initial,total_frames):
        need(type(target_bps) is int and target_bps>0 and type(total_frames) is int and total_frames>=2,'rate search scope')
        self.target=target_bps;self.q=check(initial);self.total=total_frames;self.frames=0;self.bits=0
    def budget(self,k):
        need(type(k) is int and 2<=k<=self.total-self.frames,'remaining GOP extent')
        remaining=self.total-self.frames;wanted=Fraction(self.target*k,30)
        debt=Fraction(self.bits)-Fraction(self.target*self.frames,30)
        # Limit correction to a factor of two; unreachable targets are reported.
        return max(wanted/2,min(wanted*2,wanted-debt*k/remaining))
    def proposal(self,k,attempts):
        goal=self.budget(k);need(len(attempts)<=MAX_TRIALS,'trial limit')
        if not attempts:return self.q
        used=set()
        for q,bits in attempts:
            need(check(q) not in used and type(bits) is int and bits>0,'trial observation');used.add(q)
        best=min(attempts,key=lambda x:(abs(x[1]-goal),x[0]))
        if len(attempts)>=MAX_TRIALS or abs(best[1]-goal)<=goal/20:return None
        pos=QINDEXES.index(best[0]);ratio=Fraction(best[1])/goal
        step=3 if ratio>Fraction(7,5) or ratio<Fraction(3,5) else 2 if ratio>Fraction(6,5) or ratio<Fraction(4,5) else 1
        direction=1 if ratio>1 else -1
        desired=max(0,min(len(QINDEXES)-1,pos+direction*step));available=[i for i in range(len(QINDEXES)) if QINDEXES[i] not in used and (i-pos)*direction>0]
        if not available:return None
        return QINDEXES[min(available,key=lambda i:(abs(i-desired),abs(i-pos),i))]
    def choose(self,k,attempts):
        need(0<len(attempts)<=MAX_TRIALS,'trial count')
        for i,(q,bits) in enumerate(attempts):
            need(q==self.proposal(k,attempts[:i]) and type(bits) is int and bits>0,'trial sequence')
        need(self.proposal(k,attempts) is None,'incomplete bounded search')
        goal=self.budget(k);q,bits=min(attempts,key=lambda x:(abs(x[1]-goal),x[0]))
        self.bits+=bits;self.frames+=k;self.q=q
        return dict(qindex=q,next_qindex=q,actual_bits=bits,target_bits=str(Fraction(self.target*k,30)),adjusted_target_bits=str(goal),cumulative_bits=self.bits,cumulative_frames=self.frames,debt_bits=str(Fraction(self.bits)-Fraction(self.target*self.frames,30)))
