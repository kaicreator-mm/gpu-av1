"""1080p-only retained projection lifetime adapter, no new reference owner."""
import ctypes as C
from resident_window import NativeResidentAPI,ResidentWindow
from wide_resident_sources import FRAME,WAVES
from stream_output import need

class WideResidentAPI(NativeResidentAPI):
    frame_bytes=FRAME
    def __init__(self,path):
        super().__init__(path)
        profile=self.lib.r5_d01_resident_profile;profile.argtypes=[];profile.restype=C.c_uint64
        need(profile()==FRAME,'wide resident library profile')

class WideResidentWindow(ResidentWindow):
    frame_bytes=FRAME
    waves_per_frame=WAVES
    def __init__(self,path,cubin,limit=2,*,api_factory=WideResidentAPI):
        super().__init__(path,cubin,limit,api_factory=api_factory)
    def portfolio_factory(self,original):
        base=super().portfolio_factory(original)
        class Portfolio(base):
            def __init__(self,*args,index,**kwargs):
                need(type(index) is int and 1<=index<=3,'wide resident picture')
                self.index=index;super().__init__(*args,**kwargs)
        return Portfolio
