"""Visible 1080p SM70 filter adapter, sharing the existing AdaptiveGPU owner.

No new CUDA context or DPB. The inherited kernels accept width/height; the
partial bottom SB is NONE so the omitted last internal horizontal edge is
not a valid filtering edge. All other vertical/horizontal samples are covered.
"""
from wide_filters import FRAME,PADDED,W,H,LEVELS,CDEF,maps,sha
from schedule_portfolio import need


def provider_type(base,integer,pad):
    class WideFilterGPU(base):
        def __init__(self,owner):
            super().__init__(owner)
            need(owner.geometry==(1920,1088) and self.chain_enabled,'visible filter owner profile')
            # Keep the inherited conservative padded allocation and scratch
            # reservation; only the actual input/output extent is visible.
            self.w,self.h=W,H;self.length=FRAME

        def deblock(self,raw,geometry,splits,level,chroma,sharpness,tx_splits=None,tx_grid=None):
            def run():
                need((level,chroma,sharpness)==(LEVELS[0],LEVELS[2],LEVELS[4]) and
                     tx_splits is None and tx_grid is None and len(splits)==510 and
                     all(type(v) is bool for v in splits) and not any(splits[480:]),'visible deblock scope')
                self.upload(0,raw);self.upload(3,bytes(splits))
                for vertical in (1,0):
                    for p in range(3):
                        scale=2 if p else 1;pw,ph=W//scale,H//scale;n=32//scale
                        # Last partial SB has no internal edge. Kernel floor
                        # count omits that edge, but includes all SB boundaries.
                        samples=(pw//n-1)*ph if vertical else (ph//n-1)*pw
                        self.run('deblock',samples,[self.ps[0],self.ps[3],integer(0),integer(W),integer(H),
                            integer(p),integer(vertical),integer(level),integer(chroma),integer(sharpness)],True)
                return self.chain_output(0)
            return self.perform('deblock',raw,geometry,run)

        def cdef(self,raw,geometry,skip,params):
            def run():
                need(tuple(params)==CDEF and len(skip)==2040 and all(type(x) is bool for x in skip),'visible CDEF scope')
                src=self.chain_input(raw,0);dst=self.chain_target(src)
                self.upload(3,bytes(skip))
                self.run('cdef',W*H//64,[self.ps[src],self.ps[dst],self.ps[3],integer(W),integer(H),*(integer(v) for v in CDEF)])
                return self.chain_output(dst)
            return self.perform('cdef',raw,geometry,run)

        def restoration(self,*args,**kwargs):
            raise ValueError('visible restoration not admitted')

        def admit_publication(self,index,pixels):
            try:
                need(self.chain is None and self.publication is not None and self.publication[0]==index and
                     type(pixels) is bytes and len(pixels)==PADDED and
                     pad(self.publication[1],(W,H))==pixels,'visible filter publication binding')
            except BaseException:
                self.owner.failed=True;self.owner.transaction.poison();self.owner.wave.poison();raise
    return WideFilterGPU


def specialized_source(data):
    """Only extend the exact inherited policy for the D01 compact filter route.
    Leave resource admission, CUDA execution and all other flags unchanged.
    """
    import hashlib
    need(hashlib.sha1(('blob %d'%len(data)).encode()+bytes([0])+data).hexdigest()=='046ae8be5533f7edfc9622d42e75885afce3341b','wide adaptive upstream drift')
    old='("1","0","1","0","1")+("0",)*(len(flags)-5))'
    new='("1","0","1","0","1")+("0",)*(len(flags)-5), ("0","0","0","0","0","1","1","0","0","0"))'
    s=data.decode();need(s.count(old)==1,'wide adaptive policy anchor')
    return s.replace(old,new)


def construct(cubin,native,adaptive,pad):
    # AdaptiveGPU resolves FilterGPU during its existing resource admission.
    # Scope the override to this constructor; independent GOP workers use
    # separate processes, and the resident provider owns a different thread.
    import os,inspect,types
    from pathlib import Path
    from unittest.mock import patch
    import filter_gpu
    from driver import I
    need(native.geometry==(1920,1088) and not any(v!='0' for k,v in os.environ.items() if k.startswith('GPU_AV1_EXPERIMENTAL_')),'wide compact filter policy')
    path=Path(inspect.getfile(adaptive));module=types.ModuleType('_d01_visible_adaptive')
    module.__file__=str(path)
    exec(compile(specialized_source(path.read_bytes()),str(path),'exec'),module.__dict__)
    cls=provider_type(filter_gpu.FilterGPU,I,pad)
    with patch.object(filter_gpu,'FilterGPU',cls),patch.dict(os.environ,{
            'GPU_AV1_EXPERIMENTAL_LOOP_FILTERS':'1','GPU_AV1_EXPERIMENTAL_FILTER_CHAIN':'1'}):
        return module.AdaptiveGPU(cubin,native)


class VisibleGPUFilters:
    levels=LEVELS
    cdef=CDEF
    def __init__(self,device):
        need(device.filters is not None and device.filters.chain_enabled and device.filters.length==FRAME,'explicit visible GPU filter')
        self.device=device
    def check_identity(self):
        need(not self.device.failed and not self.device.closed,'visible GPU filter session')
    def apply(self,shown,ledger):
        need(type(shown) is bytes and len(shown)==FRAME,'visible GPU input')
        self.check_identity();flags,skip=maps(ledger)
        d=self.device;i=d.epoch.active[0]
        need(d.begin_filter_chain(i,shown,(W,H),('deblock','cdef')),'visible GPU chain admission')
        db=d.deblock(shown,(W,H),list(map(bool,flags)),LEVELS[0],LEVELS[2],LEVELS[4])
        result=d.cdef(db,(W,H),list(map(bool,skip)),CDEF)
        d.finish_filter_chain(i,result)
        return result,dict(provider='native-sm70-visible',levels=LEVELS,cdef=CDEF,
            stages=[dict(stage='deblock',input_sha256=sha(shown),output_sha256=sha(db)),
                    dict(stage='cdef',input_sha256=sha(db),output_sha256=sha(result))],
            split_map_sha256=sha(flags),skip_map_sha256=sha(skip),omitted=['restoration'])


def verify_device(receipt,n):
    f=receipt['loop_filters']
    need(f is not None and f['chain_enabled'] is True and f['chain_frames']==n and
         f['calls']=={'deblock':n,'cdef':n} and not f['chain_active'] and not f['publication_pending'] and
         f['reused_uploads']==n and f['saved_upload_bytes']==n*FRAME and
         f['upload_bytes']==n*(FRAME+510+2040) and f['download_bytes']==2*n*FRAME and
         f['launches']>0 and f['stage_waits']==2*n and receipt['context_destroyed'] is True and
         not receipt['cleanup_errors'],'visible GPU filter terminal proof')
    return dict(provider='native-sm70-visible',frames=n,launches=f['launches'],h2d=f['upload_bytes'],
                d2h=f['download_bytes'],saved_h2d=f['saved_upload_bytes'])
