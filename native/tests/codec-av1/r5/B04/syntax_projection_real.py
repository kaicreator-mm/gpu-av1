"""Scoped B04 -> actual syntax and reconstructed-picture witness.
Only inter GLOBALMV: all block predictions are known from committed LAST,
so precompute the entire ready portfolio in batches of <=64. CPU route is
the same projection policy, not physical GPU evidence. GPU requires external
shared/project lease and idle admission. No product default or timing claim."""
import argparse,ctypes as C,hashlib,json,os,struct,subprocess,sys
from pathlib import Path
from unittest.mock import patch
def need(b,msg):
    if not b:raise RuntimeError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
class Symbol(C.Structure):_fields_=[("offset",C.c_uint32),("alphabet",C.c_uint16),("symbol",C.c_uint16)]
class State(C.Structure):_fields_=[("loaded_bits",C.c_uint32),("range",C.c_uint16),("replay_value",C.c_uint16),("renorm",C.c_uint8)]

class Coeff(C.Structure):_fields_=[("tx_size",C.c_uint16),("eob",C.c_uint16),("scan",C.c_int16*16)]
P=C.c_void_p;U=C.c_uint32
class Request(C.Structure):_fields_=[("n",U),("qindex",U),("ordinal",U),("source",P),("prediction",P)]
class Response(C.Structure):_fields_=[("coeff",Coeff),("ordinal",U),("status",U),("sse",C.c_int32),("recon",P),("capacity",C.c_size_t)]
def bind(lib,name,args):
    f=getattr(lib,name);f.argtypes=args;f.restype=C.c_int;return f
def main():
    p=argparse.ArgumentParser()
    for k in ("repo","bridge","entropy","input","out"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--backend",choices=("cpu","gpu"),required=True);p.add_argument("--cubin",type=Path)
    a=p.parse_args();need(os.sched_getaffinity(0)=={0},"CPU0 scope");need((a.backend=="gpu")==bool(a.cubin),"explicit route")
    sys.path.insert(0,str(a.repo/"research/g06i"))
    from encode_cli import NativeCPU,build
    from codec_aligned import codec,timing
    import adaptive_partition as ap
    import ac_wire as ac
    import deblock
    a.out.mkdir();raw=a.input.read_bytes();g=(640,384);frame=640*384*3//2
    need(len(raw)==2*frame,"two source frames");q=208
    lib=C.CDLL(str(a.entropy.resolve()))
    fn=bind(lib,"gav1_entropy_encode",[C.POINTER(Symbol),C.c_size_t,C.POINTER(C.c_uint16),C.c_size_t,C.POINTER(C.c_uint8),C.c_size_t,C.POINTER(C.c_size_t),C.POINTER(State)])
    bridge=C.CDLL(str(a.bridge.resolve()));op=bind(bridge,"r5_b04_bridge_open",[C.c_char_p,C.POINTER(P)])
    run=bind(bridge,"r5_b04_bridge_run",[P,C.POINTER(Request),C.POINTER(Response),C.c_size_t]);close=bind(bridge,"r5_b04_bridge_close",[P])
    original=ac.entropy;receipts=[];native,motion,cubin=build(a.out/"legacy-build",False,False);need(cubin is None,"reference CPU build")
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

    levels=deblock.config(0,0,0);seq,_=codec.prior.seq(g,False,False)
    with patch.object(ac,"entropy",entropy):
        tile,y,_=ap.encode_frame(raw[:frame],0,NativeCPU(native,g,qindex=q,max_frames=4),g,intra_tx=True)
    hdr,_=codec.prior.header(q,levels,None,None,True)
    first=codec.prior.obu(2,b"")+seq+hdr+tile;first_rel=len(hdr)+len(tile);reference=y
    chain=codec.inter.ReferenceChain(g);chain.publish(0,True,reference);need(chain.get(1,chain.generation)==reference,"LAST identity")
    source=raw[frame:];cache={};blocks=[];w,h=g
    for size in (64,32):
        for y in range(0,h//32,size//32):
            for x in range(0,w//32,size//32):
                for plane in range(3):
                    n=size if plane==0 else size//2
                    scale=32 if plane==0 else 16
                    s=bytes(ap.reference_prediction(source,g,plane,x*scale,y*scale,n))
                    pred=bytes(ap.reference_prediction(reference,g,plane,x*scale,y*scale,n))
                    blocks.append(((plane,x,y,n),s,pred))
    need(len(blocks)==900,"ready portfolio extent")
    handle=P();need(op(os.fsencode(a.cubin) if a.cubin else None,C.byref(handle))==0,"bridge open")
    rejects=0;waves=0
    try:
        for at in range(0,len(blocks),64):
            group=blocks[at:at+64];count=len(group)
            inputs=(Request*count)();outputs=(Response*count)();retained=[]
            for i,(key,s,pred) in enumerate(group):
                n=key[3];ss=C.create_string_buffer(s);pp=C.create_string_buffer(pred);rr=C.create_string_buffer(n*n);retained.append((ss,pp,rr))
                inputs[i]=Request(n,q,at+i,C.cast(ss,P),C.cast(pp,P));outputs[i].recon=C.cast(rr,P);outputs[i].capacity=n*n
            need(run(handle,inputs,outputs,count)==0,"batch projection");waves+=1
            for i,(key,s,pred) in enumerate(group):
                n=key[3];z=outputs[i];need(z.ordinal==at+i and z.coeff.tx_size==n,"batch identity")
                if z.status:need(z.sse==-1,"rejected candidate");rejects+=1;cache[key]=(s,pred,None);continue
                v=[0]*min(n,32)**2
                for pos,val in zip(ac.scan_for(n),z.coeff.scan):v[pos]=val
                ac.validate_coeff(v,n);rec=retained[i][2].raw
                need(z.sse==sum((x-y)**2 for x,y in zip(s,rec)),"recon SSE")
                cache[key]=(s,pred,(v,rec,z.sse))
    finally:need(close(handle)==0,"bridge release")
    orig=ap.candidates;added={};used=set();consumed=set();unique=0;rejected_sse=0;duplicates=0
    def augment(native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero=False):
        nonlocal unique,rejected_sse,duplicates
        key=(p,x,y,n);s,pr,result=cache[key]
        need(index==1 and bytes(src)==s and bytes(pred)==pr and key not in consumed,"ready candidate source/reference identity");consumed.add(key)
        choices=orig(native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero)
        if result is None:return choices
        v,rec,sse=result;anchor=choices[0]
        if any(c["coeff"]==v for c in choices):duplicates+=1;return choices
        if sse>anchor["sse_dc"]:rejected_sse+=1;return choices
        rows,ctx=ap.tx_rows(v,p,x,y,index,prof);scan=ac.scan_for(n)
        candidate=dict(coeff=v,recon=list(rec),sse=sse,bits=ap.rate(rows),rows=rows,context=ctx,nonzero=any(v),key=tuple(v[pos] for pos in sorted(scan)),dc_q=anchor["dc_q"],sse_dc=anchor["sse_dc"])
        added[key]=result;unique+=1
        return choices+[candidate]
    reports=[]
    for route in ("baseline","projection"):
        before=len(receipts)
        with patch.object(ac,"entropy",entropy),patch.object(ap,"candidates",augment if route=="projection" else orig):
            tile,y,l=ap.encode_frame(source,1,NativeCPU(native,g,qindex=q,max_frames=4),g,reference=reference,rd_zero=True)
        need(l["reference_sha256"]==sha(reference) and len(receipts)==before+1,"inter actual")
        hdr,_=codec.inter.inter_header(q,levels,False,None,None);second=codec.prior.obu(2,b"")+hdr+tile
        timing(g,[first,second],[first_rel,len(hdr)+len(tile)],[True,False])
        if route=="projection":
            need(len(consumed)==len(cache),"all ready candidates consumed")
            for b in l["blocks"]:
                for leaf in b["leaves"]:
                    for p in leaf["planes"]:
                        key=(p["plane"],leaf["x"]//32,leaf["y"]//32,p["size"])
                        if key not in added:continue
                        v,rec,sse=added[key]
                        if p["nonzero"]!=[[j,v[j]] for j in ac.scan_for(p["size"]) if v[j]]:continue
                        scale=32 if p["plane"]==0 else 16
                        got=bytes(ap.reference_prediction(y,g,p["plane"],key[1]*scale,key[2]*scale,key[3]))
                        need(got==rec and sse==p["sse"],"selected GPU-compatible reconstruction")
                        used.add(key)
        data=struct.pack("<4sHH4sHHIIII",b"DKIF",0,32,b"AV01",640,384,30,1,2,0)+b"".join(struct.pack("<IQ",len(v),i)+v for i,v in enumerate((first,second)))
        f=a.out/(route+".ivf");f.write_bytes(data)
        for decoder in ("libdav1d","libaom-av1"):
            got=subprocess.check_output(["ffmpeg","-v","error","-threads","1","-c:v",decoder,"-i",str(f),"-frames:v","2","-pix_fmt","yuv420p","-f","rawvideo","-"],timeout=20)
            need(got==reference+y,"dual decoder "+route+" "+decoder)
        row=dict(route=route,inter_bits=len(second)*8,inter_sse=l["sse"],ivf_sha256=sha(data),recon_sha256=sha(reference+y),dual_decoder=True,entropy=receipts[-1]);reports.append(row);print("B04_SYNTAX",json.dumps(row,sort_keys=True),flush=True)
    need(used,"no distinct projection selected; HOLD")
    report=dict(backend=a.backend,scope="one key + one GLOBALMV inter, fixed Q208, bounded local diagnostic",input_sha256=sha(raw),reference_sha256=sha(reference),ready=len(cache),waves=waves,arithmetic_rejects=rejects,duplicates=duplicates,sse_rejects=rejected_sse,added=unique,selected=len(used),selected_shapes={str(n):sum(k[3]==n for k in used) for n in (16,32,64)},reports=reports,symbols=sum(x["symbols"] for x in receipts))
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("B04_SYNTAX_PASS",json.dumps(report,sort_keys=True),flush=True)
if __name__=="__main__":main()
