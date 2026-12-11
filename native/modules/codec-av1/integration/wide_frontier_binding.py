"""Adapt inherited leaf-plane wave requests to the selected rolling reference.
No new scheduling, numerical policy or device ownership. One outstanding wave.
"""
from dataclasses import replace
from schedule_portfolio import need


class RollingWaveBinding:
    def __init__(self, device, owner):
        self.device=device;self.owner=owner;self.pending=None;self.failed=False
        self.waves=self.groups=self.remapped=0
        self.submit_original=device.submit_score_wave
        self.consume_original=device.consume_score_wave

    def submit(self, requests):
        try:
            p=self.owner.active
            need(not self.failed and self.pending is None and p is not None and not self.owner.failed,'rolling wave owner')
            need(type(requests) is tuple and 1<=len(requests)<=(9 if getattr(self.device,"motion_trials",False) else 3),'rolling wave extent')
            # The inherited leaf constructs a LAST-index request. Rebind only
            # that placeholder, never a caller-supplied arbitrary epoch.
            old=-1 if p.key else p.index-1;new=-1 if p.key else p.selected_index
            need(all(r.frame==p.index and r.reference_epoch==old and not r.child for r in requests),'rolling wave request identity')
            bound=tuple(replace(r,reference_epoch=new) if old!=new else r for r in requests)
            token=self.submit_original(bound)
            self.pending=(p,token,requests,bound,0)
            self.waves+=1;self.groups+=len(requests);self.remapped+=len(requests) if old!=new else 0
            return token
        except BaseException:
            self.failed=True;raise

    def consume(self,token,request):
        try:
            need(not self.failed and self.pending is not None,'rolling wave unavailable')
            p,expected,original,bound,i=self.pending
            need(self.owner.active is p and not self.owner.failed and token is expected and request is original[i],'rolling wave consume identity/order')
            value=self.consume_original(token,bound[i]);i+=1
            self.pending=None if i==len(original) else (p,expected,original,bound,i)
            return value
        except BaseException:
            self.failed=True;raise

    def finish(self,receipt):
        need(not self.failed and self.pending is None,'rolling wave incomplete')
        need(self.waves>0 and self.groups==receipt['frame_epoch']['admitted_frontier_groups'] and self.remapped<=self.groups,'rolling wave accounting')
        need(receipt['frontier_groups']<=self.groups and receipt['frontier_batches']>0 and receipt['frontier_saved_launches']>0,'rolling frontier actual work')
        return dict(waves=self.waves,groups=self.groups,remapped_groups=self.remapped)
