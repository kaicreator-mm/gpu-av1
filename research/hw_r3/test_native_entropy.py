"""Use native arithmetic payload/state on the actual reference encode path."""
import argparse,ctypes as C,sys,json,hashlib
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"g06i"))
from encode_cli import NativeCPU,execute
import ac_wire as ac
sha=lambda b:hashlib.sha256(b).hexdigest()
class Symbol(C.Structure):_fields_=[("offset",C.c_uint32),("alphabet",C.c_uint16),("symbol",C.c_uint16)]
class State(C.Structure):_fields_=[("loaded_bits",C.c_uint32),("range",C.c_uint16),("replay_value",C.c_uint16),("renorm",C.c_uint8)]
def main():
    p=argparse.ArgumentParser()
    for name in ("lib","input","native","motion","out"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();assert not a.out.exists()
    lib=C.CDLL(str(a.lib.resolve()));fn=lib.gav1_entropy_encode
    fn.argtypes=[C.POINTER(Symbol),C.c_size_t,C.POINTER(C.c_uint16),C.c_size_t,C.POINTER(C.c_uint8),C.c_size_t,C.POINTER(C.c_size_t),C.POINTER(State)]
    ref=json.loads((ROOT/"hw_r3/results/b02/trace.json").read_text());raw=a.input.read_bytes()
    assert sha(raw)==ref["input_sha256"]
    assert sha(a.native.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe" and sha(a.motion.read_bytes())=="2534360932f30a6975b1edae6aeab59941e96c9b4fc6f80951bf2f4beebc5248"
    original=ac.entropy;reports=[]
    def native(rows,*args,**kw):
        # Reference runs on a copy; actual returned bytes and arithmetic
        # state below originate from C++, not the reference payload.
        copies=[(dict(r),c) for r,c in rows]
        expected,ledger=original(copies,*args,**kw)
        tables=[];indices={};symbols=[]
        for r,c in rows:
            key=tuple(c)
            if key not in indices:indices[key]=len(tables);tables.extend(key)
            symbols.append(Symbol(indices[key],len(c),r["symbol"]))
        arr=(Symbol*len(symbols))(*symbols);cdf=(C.c_uint16*len(tables))(*tables)
        cap=(15+13*len(rows)+7)//8;out=(C.c_uint8*cap)();written=C.c_size_t()
        states=(State*len(rows))()
        assert fn(arr,len(rows),cdf,len(tables),out,cap,C.byref(written),states)==0
        payload=bytes(out[:written.value]);obu=ac.prior.obu(4,payload);assert obu==expected
        for (r,_),z,oracle in zip(rows,states,ledger["symbols"]):
            r.update(renorm=z.renorm,range=z.range,loaded_bits=z.loaded_bits,replay_value=z.replay_value)
            assert r==oracle
        # Reconstruct the actual ledger using native state and payload.
        last=states[-1];actual=dict(symbols=[r for r,_ in rows],payload_bytes=written.value,loaded_bits=last.loaded_bits,final_range=last.range,symbol_max_bits=8*written.value-last.loaded_bits,trailing_bit_position=last.loaded_bits-15)
        assert actual==ledger
        reports.append(dict(symbols=len(rows),payload_bytes=written.value,payload_sha256=sha(payload),cdf_values=len(tables),loaded_bits=last.loaded_bits))
        return obu,actual
    n=NativeCPU(a.native,(640,384),qindex=208,max_frames=4)
    with patch.object(ac,"entropy",native):
        v,y,l,_=execute(raw,(0,),n,a.motion,adaptive=True,adaptive_inter=True,rd_zero=True,partition_motion=True,half=True,intra_tx=True,tx_select=2)
    ledger=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode())
    assert len(reports)==2 and sha(v)==ref["ivf_sha256"] and sha(y)==ref["recon_sha256"] and ledger==ref["ledger_sha256"]
    # Failure atomicity: malformed CDF must not change caller outputs.
    sym=(Symbol*1)(Symbol(0,2,0));cdf=(C.c_uint16*2)(32768,32768);o=(C.c_uint8*4)(1,2,3,4);z=C.c_size_t(77);st=(State*1)()
    assert fn(sym,1,cdf,2,o,4,C.byref(z),st)==1 and list(o)==[1,2,3,4] and z.value==77
    a.out.write_text(json.dumps(dict(schema="hw-r3.p02.entropy.v1",exact=True,frames=reports,total_symbols=sum(r["symbols"] for r in reports),ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=ledger,library_sha256=sha(a.lib.read_bytes()),scope="actual reference encoder consumes native tile payload and state, Python search and syntax rows remain; no full native encoder or speed claim"),indent=2,sort_keys=True)+"\n")
    print(a.out.read_text(),flush=True)
if __name__=="__main__":main()
