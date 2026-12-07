"""Real candidate cost consumer, defer Python row creation until needed.

This is an opt-in reference experiment, not the native codec session.
CDF tables are selected by the reference; the native ABI consumes typed
probability widths. Whole ledger/IVF/recon equality catches changed RD.
"""
import argparse,ctypes as C,sys,json,random,hashlib,struct,collections
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"g06i"))
from encode_cli import NativeCPU,execute
import adaptive_partition as ap
import ac_wire as ac
from native_coeff_plan import rows
from test_native_coeff import Planner,Coeff
from test_native_entropy import Symbol,State
sha=lambda b:hashlib.sha256(b).hexdigest()
class Entry(C.Structure):_fields_=[("offset",C.c_uint16),("count",C.c_uint16)]
class Profile(C.Structure):_fields_=[("entry",(Entry*42)*12),("widths",C.c_uint16*4096),("width_count",C.c_uint16),("skip",C.c_uint8),("sign",C.c_uint8),("inter",C.c_uint8)]
class Cost(C.Structure):_fields_=[("bits",C.c_double),("symbols",C.c_uint16),("cul",C.c_uint8),("dc",C.c_uint8)]
def bits(v):return struct.pack("<d",v)
def profile(p,prof):
    # Flat immutable width table; selectors explicitly cover the fields
    # the admitted profile can emit. Deduplicate identical distributions.
    entries=[]
    entries.append((0,prof["skip_ctx"],prof["skip_cdf"]))
    if "tx_type_cdf" in prof:entries.append((1,3,prof["tx_type_cdf"]))
    for c in range(5):entries.append((2,c,prof["eob"]))
    for f,name in ((3,"extra"),(5,"base_eob"),(6,"base"),(7,"br")):
        entries.extend((f,int(c),cdf) for c,cdf in prof[name].items())
    entries.append((8,prof["sign_ctx"],ac.CDF["dc_sign"][str(int(p!=0))][str(prof["sign_ctx"])]))
    for f in (4,9,10,11):
        for c in range(42) if f==4 else (0,):entries.append((f,c,ac.UNIFORM))
    key=(prof["skip_ctx"],prof["sign_ctx"],int("tx_type_cdf" in prof),tuple((f,c,tuple(cdf)) for f,c,cdf in entries))
    return key
def compile_profile(key):
    out=Profile();out.skip,out.sign,out.inter,entries=key;cache={}
    for f,c,cdf in entries:
        assert 0<=f<12 and 0<=c<42 and len(cdf)>=2 and cdf[-1]==32768
        if cdf not in cache:
            w=[b-a for a,b in zip((0,)+cdf[:-1],cdf)];assert min(w)>0
            offset=out.width_count;assert offset+len(w)<=4096
            out.widths[offset:offset+len(w)]=w;out.width_count+=len(w);cache[cdf]=Entry(offset,len(w))
        out.entry[f][c]=cache[cdf]
    return out
def pack(v,n):
    ac.validate_coeff(v,n);q=Coeff();q.tx_size=n;scan=ac.scan_for(n);q.scan[:]=[v[k] for k in scan];q.eob=max((i+1 for i,k in enumerate(scan) if v[k]),default=0);return q
def main():
    p=argparse.ArgumentParser()
    for name in ("lib","input","native","motion","out"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();assert not a.out.exists();mod=Planner(a.lib);lib=mod.lib
    fn=lib.gav1_rate_sum;fn.argtypes=[C.POINTER(C.c_uint16),C.c_size_t,C.POINTER(C.c_double)]
    cost=lib.gav1_coeff_cost;cost.argtypes=[C.POINTER(Coeff),C.POINTER(Profile),C.POINTER(Cost)]
    def rate_widths(widths):
        arr=(C.c_uint16*len(widths))(*widths);v=C.c_double();assert fn(arr,len(arr),C.byref(v))==0;return v.value
    for w in range(1,32769):assert bits(rate_widths([w]))==bits(sum([ap.RATE_BITS[w]])),w
    rng=random.Random(706)
    for i in range(1024):
        widths=[rng.randrange(1,32769) for _ in range(rng.randrange(0,512))]
        assert bits(rate_widths(widths))==bits(sum(ap.RATE_BITS[w] for w in widths)),i
    v=C.c_double(123);assert fn((C.c_uint16*1)(0),1,C.byref(v))==1 and v.value==123
    orig_rows=ap.tx_rows;orig_rate=ap.rate;cache={};stats=collections.Counter()
    def getcost(v,p,prof):
        key=profile(p,prof)
        if key not in cache:cache[key]=compile_profile(key)
        result=Cost();q=pack(v,prof["size"]);assert cost(C.byref(q),C.byref(cache[key]),C.byref(result))==0
        return result
    # Differential across actual reference profile variants, including
    # deepest luma TX, root and chroma contexts.
    import tx_tree as tree
    cases=0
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
          r,ctx=orig_rows(v,plane,5,7,2,prof);z=getcost(v,plane,prof)
          assert bits(z.bits)==bits(orig_rate(r)) and z.symbols==len(r) and (z.cul,z.dc)==ctx;cases+=1
    class Lazy:
        def __init__(self,args,z):
            self.args=args;self.z=z;self.expanded=None
        def __iter__(self):
            if self.expanded is None:
                # The actual native plan generates rows only if consumed.
                self.expanded,ctx=rows(mod,*self.args)
                assert ctx==(self.z.cul,self.z.dc) and len(self.expanded)==self.z.symbols and bits(orig_rate(self.expanded))==bits(self.z.bits)
                stats["expanded_calls"]+=1;stats["expanded_symbols"]+=len(self.expanded)
            return iter(self.expanded)
    def actual(v,p,x,y,index,prof):
        z=getcost(v,p,prof);stats["cost_calls"]+=1;stats["cost_symbols"]+=z.symbols
        return Lazy((v,p,x,y,index,prof),z),(z.cul,z.dc)
    def rate(rows):
        if isinstance(rows,Lazy):stats["compact_rate_calls"]+=1;return rows.z.bits
        # Preserve all non-coeff/header and composite summation order.
        return orig_rate(rows)
    raw=a.input.read_bytes();ref=json.loads((ROOT/"hw_r3/results/b02/trace.json").read_text());assert sha(raw)==ref["input_sha256"]
    assert sha(a.native.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe" and sha(a.motion.read_bytes())=="2534360932f30a6975b1edae6aeab59941e96c9b4fc6f80951bf2f4beebc5248"
    # Compose actual native candidate cost with native entropy output.
    # The reference supplies selected syntax/CDF, never the returned bytes.
    ent=lib.gav1_entropy_encode
    ent.argtypes=[C.POINTER(Symbol),C.c_size_t,C.POINTER(C.c_uint16),C.c_size_t,C.POINTER(C.c_uint8),C.c_size_t,C.POINTER(C.c_size_t),C.POINTER(State)]
    def entropy(selected,*args,**kw):
        values=[];offsets={};symbols=[]
        for row,cdf in selected:
            c=tuple(cdf)
            if c not in offsets:offsets[c]=len(values);values.extend(c)
            symbols.append(Symbol(offsets[c],len(c),row["symbol"]))
        n=len(symbols);arr=(Symbol*n)(*symbols);tables=(C.c_uint16*len(values))(*values)
        cap=(15+13*n+7)//8;out=(C.c_uint8*cap)();count=C.c_size_t();states=(State*n)()
        assert ent(arr,n,tables,len(values),out,cap,C.byref(count),states)==0
        payload=bytes(out[:count.value])
        for (row,_),z in zip(selected,states):
            row.update(renorm=z.renorm,range=z.range,loaded_bits=z.loaded_bits,replay_value=z.replay_value)
        last=states[-1];stats["entropy_frames"]+=1;stats["entropy_symbols"]+=n
        ledger=dict(symbols=[r for r,_ in selected],payload_bytes=count.value,loaded_bits=last.loaded_bits,final_range=last.range,symbol_max_bits=8*count.value-last.loaded_bits,trailing_bit_position=last.loaded_bits-15)
        return ac.prior.obu(4,payload),ledger
    with patch.object(ap,"tx_rows",actual),patch.object(ap,"rate",rate),patch.object(ac,"entropy",entropy):
        ivf,recon,ledger,_=execute(raw,(0,),NativeCPU(a.native,(640,384),qindex=208,max_frames=4),a.motion,adaptive=True,adaptive_inter=True,rd_zero=True,partition_motion=True,half=True,intra_tx=True,tx_select=2)
    dig=sha(json.dumps(ledger,sort_keys=True,separators=(",",":")).encode())
    assert sha(ivf)==ref["ivf_sha256"] and sha(recon)==ref["recon_sha256"] and dig==ref["ledger_sha256"]
    assert stats["cost_calls"]==stats["compact_rate_calls"]==17333 and 0<stats["expanded_calls"]<stats["cost_calls"] and stats["entropy_frames"]==2 and stats["entropy_symbols"]==7642
    result=dict(schema="hw-r3.p02.native-rate.v1",exact=True,all_widths=32768,random_sum_cases=1024,coeff_cost_cases=cases,actual=dict(stats),profile_count=len(cache),ivf_sha256=sha(ivf),recon_sha256=sha(recon),ledger_sha256=dig,library_sha256=sha(a.lib.read_bytes()),scope="native compensated binary64 coefficient rate and context, actual reference candidate consumer lazy row expansion and native selected tile entropy; CDF profile selection and composite rate remain reference; no time/speed claim")
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n");print(a.out.read_text(),flush=True)
if __name__=="__main__":main()
