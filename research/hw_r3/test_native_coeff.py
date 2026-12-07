"""Actual compact native coefficient plan and reference row consumption."""
import argparse,ctypes as C,sys,json,random,hashlib
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"g06i"))
from encode_cli import NativeCPU,execute
import adaptive_partition as ap
import ac_wire as ac
import tx_tree as tree
from native_coeff_plan import rows,OFFSET
from test_native_data import Coeff
sha=lambda b:hashlib.sha256(b).hexdigest()
class Row(C.Structure):_fields_=[(k,C.c_int32) for k in ("field","symbol","context","ordinal","position","level")]
class Planner:
    def __init__(self,path):
        self.lib=C.CDLL(str(path.resolve()));self.fn=self.lib.gav1_coeff_plan
        self.fn.argtypes=[C.POINTER(Coeff),C.c_int,C.c_int,C.c_int,C.POINTER(Row),C.c_size_t,C.POINTER(C.c_size_t),C.POINTER(C.c_uint8),C.POINTER(C.c_uint8)]
    def plan(self,v,n,skip,sign,inter):
        ac.validate_coeff(v,n)
        q=Coeff();q.tx_size=n;scan=ac.scan_for(n);q.scan[:]=[v[k] for k in scan];q.eob=max((i+1 for i,k in enumerate(scan) if v[k]),default=0)
        out=(Row*512)();count=C.c_size_t();cul=C.c_uint8();dc=C.c_uint8()
        assert self.fn(C.byref(q),skip,sign,inter,out,512,C.byref(count),C.byref(cul),C.byref(dc))==0
        return [tuple(getattr(r,k) for k,_ in Row._fields_) for r in out[:count.value]],cul.value,dc.value
def main():
    p=argparse.ArgumentParser()
    for name in ("lib","input","native","motion","out"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();assert not a.out.exists();mod=Planner(a.lib);rng=random.Random(54);cases=0
    orig=ap.tx_rows
    for n in (16,32,64):
        for plane in (0,1,2):
            for inter in (False,True):
                for eob in range(17):
                    for _ in range(3):
                        v=[0]*min(n,32)**2
                        for k in ac.scan_for(n)[:eob]:v[k]=rng.randint(-1023,1023) if k==0 else rng.randint(-63,63)
                        if eob and not v[ac.scan_for(n)[eob-1]]:v[ac.scan_for(n)[eob-1]]=1
                        ab=[(rng.randrange(2),rng.randrange(3))];le=[(rng.randrange(2),rng.randrange(3))]
                        if n==16 and plane==0:
                            t=ap.Trial([],{},(640,384),0,0,2);prof=tree.profile(t,{(5,6):(16,ab[0]),(4,7):(16,le[0])},5,7,16,32)
                            if not inter:prof.pop("tx_type_cdf")
                        else:prof=ap.profile(n,plane,ab,le,inter)
                        assert rows(mod,v,plane,5,7,2,prof)==orig(v,plane,5,7,2,prof);cases+=1
    q=Coeff();q.tx_size=32;q.eob=2;q.scan[1]=64;out=(Row*512)();count=C.c_size_t(99);cul=C.c_uint8(77);dc=C.c_uint8(66)
    assert mod.fn(C.byref(q),0,0,0,out,512,C.byref(count),C.byref(cul),C.byref(dc))==1 and (count.value,cul.value,dc.value)==(99,77,66)
    raw=a.input.read_bytes();ref=json.loads((ROOT/"hw_r3/results/b02/trace.json").read_text());assert sha(raw)==ref["input_sha256"]
    assert sha(a.native.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe" and sha(a.motion.read_bytes())=="2534360932f30a6975b1edae6aeab59941e96c9b4fc6f80951bf2f4beebc5248"
    counts=dict(calls=0,symbols=0)
    def actual(*args):
        r=rows(mod,*args);counts["calls"]+=1;counts["symbols"]+=len(r[0]);return r
    with patch.object(ap,"tx_rows",actual):
        v,y,l,_=execute(raw,(0,),NativeCPU(a.native,(640,384),qindex=208,max_frames=4),a.motion,adaptive=True,adaptive_inter=True,rd_zero=True,partition_motion=True,half=True,intra_tx=True,tx_select=2)
    ledger=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode());assert sha(v)==ref["ivf_sha256"] and sha(y)==ref["recon_sha256"] and ledger==ref["ledger_sha256"] and counts["calls"]>0
    a.out.write_text(json.dumps(dict(schema="hw-r3.p02.coeff.v1",exact=True,cases=cases,invalid_reject=1,actual=counts,ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=ledger,library_sha256=sha(a.lib.read_bytes()),scope="C++ compact coefficient planning consumed by real reference encoder; contextual CDF mapping and RD remain Python; no native session or speed claim"),indent=2,sort_keys=True)+"\n");print(a.out.read_text())
if __name__=="__main__":main()
