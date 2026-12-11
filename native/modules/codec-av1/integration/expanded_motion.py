"""Reuse qualified motion kernels inside the expanded score context."""
from pathlib import Path
from types import SimpleNamespace
from schedule_portfolio import need
from expanded_wave import source
from wide_reference import FRAME

def motion_source(root,spec,compact):
    root=Path(root);b=root/'g06i/batch'
    return source(root/'g06e/inverse.cu',b/'adaptive_score.cu',spec)+'\n'+'\n'.join(p.read_text() for p in (
        root/'g06h/h01/search.cu',b/'partition_search.cu',root/'g06g/native/subpel_math.h',b/'fractional.cu',b/'fractional_small.h',b/'partition_fractional.cu',Path(compact)))

class Motion:
    def __init__(self,wave,native,owner,frames,*,provider=None,epoch_factory=None):
        if provider is None:
            from partition_motion_gpu import PartitionMotionGPU
            provider=PartitionMotionGPU
        if epoch_factory is None:
            from resource_contract import FrameEpoch
            from wide_epoch import rolling_epoch_type
            epoch_factory=rolling_epoch_type(FrameEpoch)
        need(wave.index==-1 and wave.frame is None and wave.pending is None,'expanded motion bind')
        self.wave=wave;self.native=native;self.d=wave.d
        self.epoch=epoch_factory(owner,frames)
        # Both the scoring and motion providers use the default stream.
        # No cross-stream sentinel or staging transaction.
        self.stream=None;self.done=self.d.event()
        self.source_ptr=wave.ps[2]
        self.source_frame=SimpleNamespace(capacity=FRAME,frame=-1,pixels=None,failed=False,retired=True)
        self.motion=provider(self,fractional=True,shared_source=True,compact_prediction=True)
        self.motion.allocate();self.failed=False
        wave.motion_owner=self
    def begin_frame(self,index,key,reference):
        need(not self.failed and self.source_frame.retired and self.source_frame.pixels is None,'expanded motion epoch begin')
        self.epoch.begin(index,key,reference)
    def stage_source(self,index,raw):
        f=self.source_frame
        need(not self.failed and self.epoch.active is not None and self.epoch.active[0]==index and f.retired and type(raw) is bytes and len(raw)==FRAME,'expanded motion source stage')
        # Wave32.encode owns the single physical upload before any motion search.
        f.frame=index;f.pixels=raw;f.retired=False
    def search(self,*args):
        try:
            need(not self.failed and not self.source_frame.retired and self.wave.frame is not None and self.wave.frame is self.source_frame.pixels and self.wave.index==self.source_frame.frame,'expanded motion uploaded epoch')
            return self.motion.search(*args)
        except BaseException:self.failed=True;raise
    def refine(self,*args):
        try:
            need(not self.failed and not self.source_frame.retired and self.wave.frame is not None and self.wave.frame is self.source_frame.pixels,'expanded fractional uploaded epoch')
            return self.motion.refine(*args)
        except BaseException:self.failed=True;raise
    def publish_frame(self,index,pixels):
        need(not self.failed and self.wave.frame is None and self.wave.pending is None and self.wave.index==index and not self.source_frame.retired,'expanded motion publish')
        self.motion.publish(index);self.epoch.publish(index,pixels)
        self.source_frame.retired=True;self.source_frame.pixels=None
    def finish(self,frames):
        m=self.motion.report();e=self.epoch.report();f=m['fractional']
        need(not self.failed and self.source_frame.retired and self.source_frame.pixels is None and self.epoch.active is None and self.epoch.published==frames-1,'expanded motion completion')
        need(not m['active'] and m['frames']==f['frames']==frames-1 and m['shared_source_frames']==frames-1 and m['upload_bytes']==(frames-1)*FRAME and m['searches']==f['searches']>0,'expanded motion accounting')
        return dict(motion=m,epoch=e,launches=m['launches']+f['launches'])
