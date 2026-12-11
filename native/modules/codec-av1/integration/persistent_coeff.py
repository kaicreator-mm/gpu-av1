"""Pinned sparse coefficient syntax planner for the actual selected Q context."""
import ctypes as C
from contextlib import contextmanager
from pathlib import Path
from time import monotonic_ns
from schedule_portfolio import need
from stream_output import digest_file
from wide_pipeline import check_pin

FIELDS=("all_zero","inter_tx_type","eob","eob_extra","eob_extra_bit","coeff_base_eob","coeff_base","coeff_br","dc_sign","sign_bit","golomb_length_bit","golomb_data_bit")
OFFSET=[[0,1,6,6,21],[1,6,6,21,21],[6,6,21,21,21],[6,21,21,21,21],[21,21,21,21,21]]
SCAN=[0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5]
class Sparse(C.Structure):
    _fields_=[('tx_size',C.c_uint16),('eob',C.c_uint16),('scan',C.c_int16*16)]
class Row(C.Structure):
    _fields_=[(k,C.c_int32) for k in ('field','symbol','context','ordinal','position','level')]
class NativeCoeff:
    def __init__(self,pin,ap):
        check_pin(pin);self.path=Path(pin['path']);self.ap=ap;self.ac=ac=ap['ac']
        c=ac.CDF['dct_dct_context']
        need(c['sig_ref_diff_offset_2d']==[[0,1],[1,0],[1,1],[0,2],[2,0]] and c['mag_ref_offset_2d']==[[0,1],[1,0],[1,1]] and c['coeff_base_ctx_offset_tx32']==c['coeff_base_ctx_offset_tx64']==ap['T']['offset16']==OFFSET and ac.SCAN==SCAN,'native coefficient context pins')
        self.lib=C.CDLL(str(self.path));self.fn=self.lib.gav1_coeff_plan
        self.fn.argtypes=[C.POINTER(Sparse),C.c_int,C.c_int,C.c_int,C.POINTER(Row),C.c_size_t,C.POINTER(C.c_size_t),C.POINTER(C.c_uint8),C.POINTER(C.c_uint8)]
        self.fn.restype=C.c_int
        self.buffer=(Row*512)();self.written=C.c_size_t();self.cul=C.c_uint8();self.dc=C.c_uint8()
        self.stats=dict(library_sha256=pin['sha256'],calls=0,symbols=0,wall_ns=0);self.failed=False
    def rows(self,v,p,x,y,index,prof):
        need(not self.failed,'native coefficient session failed')
        try:
            start=monotonic_ns();ac=self.ac
            need(prof is not None and prof.get('offset',OFFSET)==OFFSET,'native coefficient profile')
            n=prof['size'];ac.validate_coeff(v,n);scan=ac.scan_for(n)
            values=[v[i] for i in scan];eob=max((i+1 for i,a in enumerate(values) if a),default=0)
            sparse=Sparse(n,eob,(C.c_int16*16)(*values))
            need(self.fn(C.byref(sparse),prof['skip_ctx'],prof['sign_ctx'],int('tx_type_cdf' in prof),self.buffer,512,C.byref(self.written),C.byref(self.cul),C.byref(self.dc))==0,'native coefficient plan')
            out=[];ptype=str(int(p!=0))
            need(0<self.written.value<=512,'native coefficient row extent')
            for i in range(self.written.value):
                r=self.buffer[i];f,s,c=r.field,r.symbol,r.context
                need(0<=f<len(FIELDS),'native coefficient field')
                name=FIELDS[f]
                if f==0:cdf=prof['skip_cdf']
                elif f==1:cdf=prof['tx_type_cdf']
                elif f==2:cdf=prof['eob'];name='eob_pt_256' if n==16 else 'eob_pt_1024'
                elif f in (3,5,6,7):cdf=prof[{3:'extra',5:'base_eob',6:'base',7:'br'}[f]][str(c)]
                elif f==8:cdf=ac.CDF['dc_sign'][ptype][str(c)]
                else:cdf=ac.UNIFORM
                ac.append_symbol(out,name,s,cdf,index,x,y,p,c,r.ordinal,r.position,r.level)
            self.stats['calls']+=1;self.stats['symbols']+=len(out);self.stats['wall_ns']+=monotonic_ns()-start
            return out,(self.cul.value,self.dc.value)
        except BaseException:
            self.failed=True;raise
    def finish(self):
        need(not self.failed and self.stats['calls']>0 and digest_file(self.path)==self.stats['library_sha256'],'native coefficient terminal evidence')
        return dict(self.stats)
@contextmanager
def coeff_scope(pin,encoder):
    if pin is None:
        yield None;return
    ap=encoder.__globals__;provider=NativeCoeff(pin,ap)
    original=ap['tx_rows'];ap['tx_rows']=provider.rows
    try:yield provider
    finally:ap['tx_rows']=original
