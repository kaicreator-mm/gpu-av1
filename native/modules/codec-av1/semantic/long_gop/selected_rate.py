"""C02 native entropy + actual rate-controller binding, selected packet only."""
import ctypes as C
from packet_feedback_real import Symbol,State,Config,Plan,Decision,RateState,bind,need,sha
from unittest.mock import patch
class Entropy:
    def __init__(self,lib,ac):
        self.lib=C.CDLL(str(lib));self.ac=ac
        self.fn=bind(self.lib,"gav1_entropy_encode",[C.POINTER(Symbol),C.c_size_t,C.POINTER(C.c_uint16),C.c_size_t,C.POINTER(C.c_uint8),C.c_size_t,C.POINTER(C.c_size_t),C.POINTER(State)])
    def encode(self,call):
        fn=self.fn;ac=self.ac;original=ac.entropy;receipts=[]
        def entropy(rows,*args,**kw):
            expected,ledger=original([(dict(r),c) for r,c in rows],*args,**kw)
            tables=[];indices={};syms=[]
            for r,c in rows:
                key=tuple(c)
                if key not in indices:indices[key]=len(tables);tables.extend(key)
                syms.append(Symbol(indices[key],len(c),r["symbol"]))
            ss=(Symbol*len(syms))(*syms);cdf=(C.c_uint16*len(tables))(*tables);cap=(15+13*len(syms)+7)//8;out=(C.c_uint8*cap)();written=C.c_size_t();states=(State*len(syms))()
            need(fn(ss,len(syms),cdf,len(tables),out,cap,C.byref(written),states)==0,"native entropy")
            payload=bytes(out[:written.value]);obu=ac.prior.obu(4,payload);need(obu==expected,"reference payload mismatch")
            for (r,_),z,oracle in zip(rows,states,ledger["symbols"]):
                r.update(renorm=z.renorm,range=z.range,loaded_bits=z.loaded_bits,replay_value=z.replay_value);need(r==oracle,"native state")
            receipts.append(dict(symbols=len(syms),payload_bytes=written.value,payload_sha256=sha(payload)))
            return obu,ledger
        with patch.object(ac,"entropy",entropy):result=call()
        need(len(receipts)==1,"actual native entropy per trial")
        return result,receipts[0]

class Rate:
    def __init__(self,lib,target):
        self.lib=C.CDLL(str(lib));P=C.c_void_p;U=C.c_uint32;L=C.c_uint64
        self.create=bind(self.lib,"gav1_r5_rate_create",[C.POINTER(Config),C.POINTER(P)])
        self.destroy=bind(self.lib,"gav1_r5_rate_destroy",[P],None)
        self.begin=bind(self.lib,"gav1_r5_rate_begin",[P,U,C.POINTER(Plan)])
        self.observe=bind(self.lib,"gav1_r5_rate_observe",[P,L,U,U,C.POINTER(Plan),C.POINTER(Decision)])
        self.commit=bind(self.lib,"gav1_r5_rate_commit",[P,C.POINTER(Decision)])
        self.get=bind(self.lib,"gav1_r5_rate_get",[P,C.POINTER(RateState)])
        self.abort=bind(self.lib,"gav1_r5_rate_abort",[P,L])
        self.cfg=Config(C.sizeof(Config),target,target*2,target,208)
        self.handle=P();need(self.create(C.byref(self.cfg),C.byref(self.handle))==0,"rate create")
        self.token=None
    def __enter__(self):return self
    def __exit__(self,*args):
        if self.token is not None:need(self.abort(self.handle,self.token)==0,"rate abort")
        self.destroy(self.handle)
    def state(self):
        v=RateState();need(self.get(self.handle,C.byref(v))==0,"rate state")
        return {k:getattr(v,k) for k,_ in RateState._fields_}
    def select(self,complexity,trial):
        p=Plan();need(self.begin(self.handle,complexity,C.byref(p))==0,"rate begin")
        self.token=p.token;candidates={};rows=[]
        while True:
            q=p.qindex;need(q not in candidates and len(rows)<3,"rate trial bound")
            result=trial(q);packet,y,*_=result;bits=8*len(packet)
            candidates[q]=result;rows.append(dict(q=q,bits=bits,packet_sha256=sha(packet),recon_sha256=sha(y)))
            nxt=Plan();d=Decision();rc=self.observe(self.handle,p.token,q,bits,C.byref(nxt),C.byref(d))
            if rc==4:p=nxt;continue
            need(rc==0 and d.qindex in candidates and d.bits==8*len(candidates[d.qindex][0]),"selected actual packet")
            return candidates[d.qindex],d,rows
    def accept(self,d):
        need(self.token==d.token and self.commit(self.handle,C.byref(d))==0,"selected rate commit")
        self.token=None;v=self.state()
        need(v["pending"]==0 and v["fullness"]+v["drained_bits"]==self.cfg.initial_fullness+v["bits"] and v["fullness"]<=self.cfg.buffer_bits,"rate conservation")
        return v
