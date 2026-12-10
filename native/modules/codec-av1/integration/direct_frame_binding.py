"""Optional direct host-to-resident frame binding; not a DMA roundtrip proof."""
from hashlib import sha256
from pathlib import Path
from stream_output import need

FRAME=368640

class DirectFrameBinding:
    def __init__(self,lib,source,reference):
        need(type(source) is bytes and type(reference) is bytes and len(source)==len(reference)==FRAME,'direct frame extent')
        self.lib=Path(lib);self.source=source;self.reference=reference;self.calls=0
        self._receipt=dict(mode='direct_resident_binding',frame_bytes=FRAME,
                           source_sha256=sha256(source).hexdigest(),reference_sha256=sha256(reference).hexdigest(),
                           handoff_h2d=0,handoff_d2h=0,scope='host identity only; device validation in resident provider')

    def __call__(self,lib,source,reference):
        need(self.calls==0 and Path(lib)==self.lib and source is self.source and reference is self.reference,'direct frame identity')
        self.calls+=1
        return source,reference,self._receipt.copy()

    def verify(self,receipt):
        need(self.calls==1 and receipt==self._receipt,'direct frame receipt')
