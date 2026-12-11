"""Bind the inherited GPU frame epoch to the actual codec-owned rolling plan.
No extra picture storage or second DPB.
"""
from schedule_portfolio import need


def rolling_epoch_type(base):
    class RollingEpoch(base):
        def __init__(self,owner,max_frames):
            super().__init__(owner.frame_bytes,max_frames)
            self.owner=owner;self.non_last=0;self.inter=0

        def begin(self,index,key,reference):
            o=self.owner;p=o.active
            need(not o.failed and p is not None and p.index==index==o.next_index and
                 p.generation==o.generation and p.key is key and self.active is None and
                 index==self.published+1 and index<self.max_frames,'rolling GPU epoch order')
            if key:
                need(reference is None and p.reference is None,'rolling GPU key reference')
                selected=-1
            else:
                need(type(reference) is bytes and len(reference)==self.frame_bytes and
                     reference is o.get(index,p.generation) and reference is p.reference and
                     o.slots[p.selected_slot]==(p.selected_index,p.generation,reference) and
                     0<=p.selected_index<=self.published,'rolling GPU reference identity')
                # The selected reference can be older than the last picture.
                # Bind the existing motion provider to this exact epoch.
                from hashlib import sha256
                self.reference_digest=sha256(reference).digest()
                selected=p.selected_index;self.inter+=1;self.non_last+=int(selected!=self.published)
            self.active=(index,selected)

        def publish(self,index,pixels):
            o=self.owner;p=o.active
            need(not o.failed and p is not None and p.index==index and
                 p.generation==o.generation and o.next_index==index and
                 self.active==(index,-1 if p.key else p.selected_index),'rolling GPU publication binding')
            super().publish(index,pixels)

        def report(self):
            return dict(super().report(),rolling_inter=self.inter,rolling_non_last=self.non_last)
    return RollingEpoch
