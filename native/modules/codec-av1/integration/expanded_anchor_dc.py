"""Opt-in native DC36 projection early exit; not a legacy provider replacement."""
from expanded_anchor import Anchor32
from expanded_fast_dc import eligible
from schedule_portfolio import need

class AnchorDC32(Anchor32):
    def __init__(self,native,scans,data,validate,lib):
        super().__init__(native,scans,data,validate,lib)
        self.gated=self.lib.d01_inter_anchor32_dc36
        self.gated.argtypes=self.inter.argtypes
        self.gated.restype=self.inter.restype
        self.inter=self.gated
        self.stats.update(dc36_skipped=0,projected_inter=0,avoided_ac_projections=0,formal_authority=False)
    def __call__(self,n,src,pred,pairs,ordinal):
        result=super().__call__(n,src,pred,pairs,ordinal)
        if pairs is not None:
            if eligible(n,result[0]):
                need(not any(result[3][1:]),'DC36 unexpected AC')
                self.stats['dc36_skipped']+=1
                self.stats['avoided_ac_projections']+=31
            else:self.stats['projected_inter']+=1
        return result
    def finish(self):
        s=super().finish()
        need(s['inter_anchors']==s['projected_inter']+s['dc36_skipped'] and s['avoided_ac_projections']==31*s['dc36_skipped'],'DC36 native accounting')
        return s
