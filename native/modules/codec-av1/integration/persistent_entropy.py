"""Pinned C01 native entropy, direct payload and arithmetic ledger.
Restricted to the fixed-GOP plain 1080p partition path. No reference
re-encoding, fallback, or change to the selected symbols or CDF context.
"""
import ctypes as C
from contextlib import contextmanager
from pathlib import Path
from time import monotonic_ns
from unittest.mock import patch
from schedule_portfolio import need
from wide_pipeline import check_pin
from stream_output import digest_file

class Symbol(C.Structure):
    _fields_=[('offset',C.c_uint32),('alphabet',C.c_uint16),('symbol',C.c_uint16)]

class State(C.Structure):
    _fields_=[('loaded_bits',C.c_uint32),('range',C.c_uint16),('replay_value',C.c_uint16),('renorm',C.c_uint8)]

class NativeEntropy:
    def __init__(self,pin,ac):
        check_pin(pin);self.path=Path(pin["path"])
        self.pin=dict(pin);self.ac=ac
        self.lib=C.CDLL(str(self.path));self.fn=self.lib.gav1_entropy_encode
        self.fn.argtypes=[C.POINTER(Symbol),C.c_size_t,C.POINTER(C.c_uint16),C.c_size_t,C.POINTER(C.c_uint8),C.c_size_t,C.POINTER(C.c_size_t),C.POINTER(State)]
        self.fn.restype=C.c_int
        self.stats=dict(library_sha256=pin['sha256'],frames=0,symbols=0,payload_bytes=0,wall_ns=0)
        self.failed=False
    def encode(self,rows,geometry=(192,256),motion=False,partition=False,partition_inter=False,partition_motion=False,tx_select=False,restoration=None,intra_tx=False):
        need(not self.failed,'native entropy session failed')
        try:
            start=monotonic_ns()
            need(geometry==(1920,1088) and partition is True and motion is False and not tx_select and restoration is None and not intra_tx and type(partition_inter) is bool and partition_motion is partition_inter,'native entropy profile')
            cap=510*(4*(901 if partition_motion else 864)+1)
            n=len(rows);need(0<n<=cap,'native entropy symbol cap')
            ss=(Symbol*n)();tables=[];indices={}
            for i,(r,c) in enumerate(rows):
                key=tuple(c);v=r['symbol']
                need(type(v) is int and 2<=len(key)<=32 and 0<=v<len(key),'native entropy symbol domain')
                off=indices.get(key)
                if off is None:
                    need(all(type(x) is int and 0<x<=32768 for x in key) and key[-1]==32768 and all(a<b for a,b in zip(key,key[1:])),'native entropy CDF domain')
                    off=len(tables);indices[key]=off;tables.extend(key)
                ss[i]=Symbol(off,len(key),v)
            cdf=(C.c_uint16*len(tables))(*tables)
            size=(15+13*n+7)//8;out=(C.c_uint8*size)();written=C.c_size_t();states=(State*n)()
            need(self.fn(ss,n,cdf,len(tables),out,size,C.byref(written),states)==0,'native entropy arithmetic failure')
            need(2<=written.value<=size,'native entropy payload bound')
            payload=bytes(out[:written.value]);last=states[-1]
            for (r,_),z in zip(rows,states,strict=True):
                r.update(renorm=z.renorm,range=z.range,loaded_bits=z.loaded_bits,replay_value=z.replay_value)
            ledger=dict(symbols=[r for r,_ in rows],payload_bytes=len(payload),loaded_bits=last.loaded_bits,final_range=last.range,symbol_max_bits=8*len(payload)-last.loaded_bits,trailing_bit_position=last.loaded_bits-15)
            self.stats['frames']+=1;self.stats['symbols']+=n;self.stats['payload_bytes']+=len(payload);self.stats['wall_ns']+=monotonic_ns()-start
            return self.ac.prior.obu(4,payload),ledger
        except BaseException:
            self.failed=True;raise
    def finish(self,n):
        need(not self.failed and self.stats['frames']==n and self.stats['symbols']>0 and digest_file(self.path)==self.pin['sha256'],'native entropy terminal evidence')
        return dict(self.stats)

@contextmanager
def entropy_scope(pin,encoder):
    if pin is None:
        yield None;return
    # Resolve the actual selected quantizer's module (including isolated
    # low-Q context), rather than replacing an unrelated global module.
    ac=encoder.__globals__['ac'];provider=NativeEntropy(pin,ac)
    with patch.object(ac,'entropy',provider.encode):
        yield provider
