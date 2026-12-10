"""B05 bounded B04 projection portfolio for B03 motion finalists.
Source and prediction are exact host-mediated bytes from committed LAST.
No device-pointer export, new scheduler or alternate normative owner.
"""
import ctypes as C
import os
from hashlib import sha256
from syntax_projection_real import Request,Response,P,bind

def need(ok,why):
    if not ok:raise RuntimeError(why)
def key(p,x,y,n,pred):return (p,x,y,n,sha256(pred).hexdigest())

class Portfolio:
    def __init__(self,bridge,cubin,q,ap,ac):
        self.lib=C.CDLL(str(bridge))
        self.open=bind(self.lib,"r5_b04_bridge_open",[C.c_char_p,C.POINTER(P)])
        self.run=bind(self.lib,"r5_b04_bridge_run",[P,C.POINTER(Request),C.POINTER(Response),C.c_size_t])
        self.close=bind(self.lib,"r5_b04_bridge_close",[P])
        self.handle=P();self.ap=ap;self.ac=ac;self.q=q
        self.orig=ap.candidates;self.current={};self.added={}
        self.stats=dict(waves=0,ready=0,rejects=0,duplicates=0,sse_rejects=0,added=0,consumed=0)
        need(self.open(os.fsencode(cubin) if cubin else None,C.byref(self.handle))==0,"projection provider open")
    def __enter__(self):return self
    def __exit__(self,*args):
        need(self.close(self.handle)==0,"projection provider close")
    def prepare(self,x,y,size,blocks):
        need(size in (32,64) and 1<=len(blocks)<=16,"bounded finalist set")
        self.current={};jobs={}
        for src,pred in blocks:
            off=0
            for p,n in enumerate((size,size//2,size//2)):
                end=off+n*n;s,pr=src[off:end],pred[off:end];off=end
                need(len(s)==len(pr)==n*n,"plane extent")
                k=key(p,x,y,n,pr)
                if k in jobs:need(jobs[k]==(s,pr),"duplicate identity")
                jobs[k]=(s,pr)
            need(off==len(src)==len(pred),"packed extent")
        count=len(jobs);need(1<=count<=48,"wave cap")
        inputs=(Request*count)();outputs=(Response*count)();retained=[]
        for i,(k,(s,pr)) in enumerate(jobs.items()):
            n=k[3];ss=C.create_string_buffer(s);pp=C.create_string_buffer(pr);rr=C.create_string_buffer(n*n)
            retained.append((ss,pp,rr));inputs[i]=Request(n,self.q,i,C.cast(ss,P),C.cast(pp,P))
            outputs[i].recon=C.cast(rr,P);outputs[i].capacity=n*n
        need(self.run(self.handle,inputs,outputs,count)==0,"projection provider failed")
        self.stats["waves"]+=1;self.stats["ready"]+=count
        for i,(k,(s,pr)) in enumerate(jobs.items()):
            n=k[3];z=outputs[i]
            need(z.ordinal==i and z.coeff.tx_size==n,"returned identity")
            if z.status:
                need(z.sse==-1,"rejected result");self.stats["rejects"]+=1;result=None
            else:
                v=[0]*min(n,32)**2
                for pos,val in zip(self.ac.scan_for(n),z.coeff.scan):v[pos]=val
                self.ac.validate_coeff(v,n);rec=retained[i][2].raw
                need(z.sse==sum((a-b)**2 for a,b in zip(s,rec)),"returned SSE")
                result=(v,rec,z.sse)
            self.current[k]=(s,pr,result)
    def augment(self,native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero=False):
        s,pr=bytes(src),bytes(pred);k=key(p,x,y,n,pr)
        need(index==1 and k in self.current,"unprepared or stale region")
        a,b,result=self.current[k];need(a==s and b==pr,"exact source/prediction")
        self.stats["consumed"]+=1
        choices=self.orig(native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero)
        if result is None:return choices
        v,rec,sse=result;anchor=choices[0]
        if any(c["coeff"]==v for c in choices):self.stats["duplicates"]+=1;return choices
        if sse>anchor["sse_dc"]:self.stats["sse_rejects"]+=1;return choices
        rows,ctx=self.ap.tx_rows(v,p,x,y,index,prof);scan=self.ac.scan_for(n)
        c=dict(coeff=v,recon=list(rec),sse=sse,bits=self.ap.rate(rows),rows=rows,context=ctx,nonzero=any(v),key=tuple(v[pos] for pos in sorted(scan)),dc_q=anchor["dc_q"],sse_dc=anchor["sse_dc"])
        if k in self.added:need(self.added[k]==result,"candidate changed between trials")
        self.added[k]=result;self.stats["added"]+=1
        return choices+[c]
    def selected(self,ledger,recon,reference,native,g):
        count=0;nonzero_motion=0
        for b in ledger["blocks"]:
            for leaf in b["leaves"]:
                x,y,size=leaf["x"]//32,leaf["y"]//32,leaf["size"];mv=tuple(leaf["mv"])
                for p in leaf["planes"]:
                    plane,n=p["plane"],p["size"];scale=32 if plane==0 else 16
                    pred=bytes(native.predict_partition(reference,g,plane,x,y,size,mv) if any(v%16 for v in mv) else self.ap.reference_prediction(reference,g,plane,x*scale,y*scale,n,mv))
                    k=key(plane,x,y,n,pred)
                    if k not in self.added:continue
                    v,rec,sse=self.added[k]
                    if p["nonzero"]!=[[j,v[j]] for j in self.ac.scan_for(n) if v[j]]:continue
                    got=bytes(self.ap.reference_prediction(recon,g,plane,x*scale,y*scale,n))
                    need(got==rec and p["sse"]==sse,"selected finalist reconstruction")
                    count+=1;nonzero_motion+=int(any(mv))
        return dict(selected=count,selected_nonzero_motion=nonzero_motion)
