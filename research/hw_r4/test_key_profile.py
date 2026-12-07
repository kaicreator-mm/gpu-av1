"""Native key profile selector and actual key-frame candidate-cost differential.
Reference still owns traversal and syntax; no native session claim."""
import argparse,ctypes as C,hashlib,json,sys
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/"research/hw_r3"),str(ROOT/"research/g06i")]
from test_native_rate import profile,compile_profile,pack,Profile,Cost,ap,ac,bits,Coeff
from encode_cli import NativeCPU
import intra_tx
from collections import Counter
sha=lambda b:hashlib.sha256(b).hexdigest()
class Ctx(C.Structure):_fields_=[("cul",C.c_uint8),("dc",C.c_uint8)]
def main():
    p=argparse.ArgumentParser()
    for name in ("lib","native","input","out"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();assert not a.out.exists()
    raw=a.input.read_bytes();ref=json.loads((ROOT/"research/hw_r3/results/b02/trace.json").read_text())
    assert sha(raw)==ref["input_sha256"] and sha(a.native.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe"
    lib=C.CDLL(str(a.lib));fn=lib.gav1_key_profile
    fn.argtypes=[C.c_uint16,C.c_uint8,C.c_uint8,C.POINTER(Ctx),C.POINTER(Ctx),C.c_size_t,C.POINTER(C.c_uint8),C.POINTER(C.POINTER(Profile))]
    cost=lib.gav1_coeff_cost;cost.argtypes=[C.POINTER(Coeff),C.POINTER(Profile),C.POINTER(Cost)]
    stats=Counter()
    def widths(z):
        return {(f,c):tuple(z.widths[e.offset:e.offset+e.count]) for f in range(12) for c in range(42) if (e:=z.entry[f][c]).count}
    cache={}
    def select(n,p,split,ab,le,w,reference):
        count=len(ab);aa=(Ctx*count)(*(Ctx(*x) for x in ab));ll=(Ctx*count)(*(Ctx(*x) for x in le))
        ww=None if w is None else (C.c_uint8*(2*count))(*w);ptr=C.POINTER(Profile)()
        assert fn(n,p,split,aa,ll,count,ww,C.byref(ptr))==0
        z=ptr.contents;key=profile(p,reference)
        if key not in cache:cache[key]=compile_profile(key)
        other=cache[key]
        assert (z.skip,z.sign,z.inter)==(other.skip,other.sign,other.inter) and widths(z)==widths(other)
        stats["profile_checks"]+=1
        return ptr
    # All skip/sign families, including weighted bottom-edge cases.
    for n,p,split,count in ((64,0,0,2),(32,0,0,1),(32,1,0,2),(16,1,0,1),(32,0,1,1)):
        for acul in (0,1,4,63):
          for lcul in (0,1,4,63):
           for adc in (0,1,2):
            for ldc in (0,1,2):
             ab=[(acul,adc)]*count;le=[(lcul,ldc)]*count
             w=[4]*count+[2]*count
             prof=ap.sub_profile(ab,le,w) if split else ap.profile(n,p,ab,le,False,w)
             if split:prof.pop("tx_type_cdf",None)
             select(n,p,split,ab,le,w,prof)
    pre=stats["profile_checks"]
    orig=ap.Trial.coeff_profile;orig_sub=intra_tx.profile;orig_rows=ap.tx_rows;orig_rate=ap.rate
    def root(t,p,x,y,size,inter_frame=False):
        assert not inter_frame
        prof=orig(t,p,x,y,size,inter_frame);ab,le=t.contexts(p,x,y,size//32)
        w=None
        if t.visible_height is not None:
            step=32 if not p else 16;vh=t.visible_height if not p else t.visible_height//2
            w=[step//4]*(size//32)+[min(step,vh-(y+j)*step)//4 for j in range(size//32)]
        return dict(prof,native_profile=select(size if not p else size//2,p,0,ab,le,w,prof))
    def sub(t,x,y,local):
        prof=orig_sub(t,x,y,local);ab,le=ap.sub_contexts(t,x,y,local)
        return dict(prof,native_profile=select(32,0,1,ab,le,ap.sub_sign_weights(t,y),prof))
    class CostRows(list):
        def __init__(self,rows,cost):
            super().__init__(rows);self.bits=cost
    def rate(rows):
        if isinstance(rows,CostRows):stats["native_rate_consumed"]+=1;return rows.bits
        return orig_rate(rows)
    def rows(v,p,x,y,i,prof):
        rr,ctx=orig_rows(v,p,x,y,i,prof);q=pack(v,prof["size"]);z=Cost()
        assert cost(C.byref(q),prof["native_profile"],C.byref(z))==0
        assert bits(z.bits)==bits(orig_rate(rr)) and z.symbols==len(rr) and (z.cul,z.dc)==ctx
        stats["actual_cost_checks"]+=1;stats["actual_symbols"]+=len(rr)
        return CostRows(rr,z.bits),ctx
    source=raw[:640*384*3//2]
    def encode():return ap.encode_frame(source,0,NativeCPU(a.native,(640,384),qindex=208,max_frames=4),(640,384),rd_zero=True,intra_tx=True)
    base=encode()
    with patch.object(ap.Trial,"coeff_profile",root),patch.object(intra_tx,"profile",sub),patch.object(ap,"tx_rows",rows),patch.object(ap,"rate",rate):
        got=encode()
    assert got==base and stats["actual_cost_checks"]==stats["native_rate_consumed"]>0
    result=dict(schema="hw-r4.n02.key-profile.v1",exact=True,profile_cases=pre,actual_profile_checks=stats["profile_checks"]-pre,actual_cost_checks=stats["actual_cost_checks"],actual_symbols=stats["actual_symbols"],native_rate_consumed=stats["native_rate_consumed"],tile_sha256=sha(got[0]),recon_sha256=sha(got[1]),ledger_sha256=sha(json.dumps(got[2],sort_keys=True,separators=(",",":")).encode()),input_sha256=sha(source),library_sha256=sha(a.lib.read_bytes()),scope="actual reference key-frame traversal consumes native immutable CDF selector and native coefficient cost; native controller/session not yet implemented, no timing or physical CUDA claim")
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n");print(a.out.read_text())
if __name__=="__main__":main()
