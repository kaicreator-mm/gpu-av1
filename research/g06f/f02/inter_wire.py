#!/usr/bin/env python3
"""Admitted fixed-profile single LAST reference, identity GLOBALMV, DC residual.
Developer implementation; external decoder/independent acceptance required.
"""
import hashlib
import struct
import time
import sys
from fractions import Fraction
from pathlib import Path
from bisect import bisect_left

RESEARCH=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(RESEARCH/"g06e"))
import dc_wire as dc
import inverse_scalar as inverse
from dc_wire import prior
W,H,FRAME=dc.W,dc.H,dc.FRAME
SPEC="4f2ff41559ab4ac241d1957a17e1f1c2814e26d2"

def need(ok,msg):
    if not ok: raise ValueError(msg)
def sha(x): return hashlib.sha256(x).hexdigest()

def inter_header(qindex=128,levels=(0,0,0,0,0),tx_select=False,cdef=None,restoration=None):
    need(type(qindex) is int and 121<=qindex<=255,"qctx3 qindex")
    b=prior.Bits()
    fields=[("show_existing_frame",1,0),("frame_type",2,1),("show_frame",1,1),
            ("error_resilient_mode",1,1),("disable_cdf_update",1,1),
            ("frame_size_override_flag",1,0),("refresh_frame_flags",8,1)]
    fields += [(f"ref_frame_idx[{i}]",3,i) for i in range(7)]
    fields += [("render_and_frame_size_different",1,0),("allow_high_precision_mv",1,0),
               ("is_filter_switchable",1,0),("interpolation_filter",2,0),
               ("is_motion_mode_switchable",1,0),("uniform_tile_spacing_flag",1,1),
               ("increment_tile_cols_log2",1,0),("increment_tile_rows_log2",1,0),
               ("base_q_idx",8,qindex),("delta_coded_YDc",1,0),("delta_coded_UDc",1,0),
               ("delta_coded_UAc",1,0),("using_qmatrix",1,0),("segmentation_enabled",1,0),
               ("delta_q_present",1,0),*prior.filter_fields(levels),*prior.cdef_fields(cdef),*prior.restoration_fields(restoration),
               ("tx_mode_select",1,int(bool(tx_select))),("reference_select",1,0),("reduced_tx_set",1,1)]
    fields += [(f"is_global[{i}]",1,0) for i in range(7)]
    for name,n,v in fields: b.put(name,n,v)
    return prior.obu(3,b.finish(160)),b.ledger

class ReferenceChain:
    """Publish only complete reconstructed immutable frames, with generation/order."""
    def __init__(self,geometry=(192,256)):
        need(geometry in ((192,256),(640,384),(1920,1088)),"reference geometry")
        self.frame_bytes=geometry[0]*geometry[1]*3//2
        self.generation=0
        self.next_index=0
        self.slots=[None]*8
    def get(self,index,generation):
        need(index==self.next_index and generation==self.generation,"stale reference request")
        need(index>0 and all(s is not None for s in self.slots[:7]),"missing valid references")
        need(self.slots[0][0]==index-1 and self.slots[0][1]==generation,"invalid LAST generation")
        return self.slots[0][2]
    def publish(self,index,key,recon):
        need(index==self.next_index and type(recon) is bytes and len(recon)==self.frame_bytes,"invalid reference publication")
        need(key or index>0 and self.slots[0] is not None,"first frame must be key")
        if key:
            self.generation+=1
            self.slots=[(index,self.generation,recon)]*8
        else:
            self.slots[0]=(index,self.generation,recon)
        self.next_index+=1
        return [s[0] if s else None for s in self.slots]

# Exact static non-coeff CDF rows in pinned spec 10.additional.tables.md
# Default_Is_Inter (1589), Single_Ref (1646), New_Mv (1552), Zero_Mv (1563).
SINGLE_REF=((4897,1555,4236,8650,904,1444),
            (16973,16751,19647,24773,11014,15087),
            (29744,30279,31194,31895,26875,30304))
NEW_MV=(24035,16630,15339,8386,12222,4676)
def inter_symbols(qs):
    # Reuse only the accepted DC coefficient, partition and skip rows. Replace
    # both intra-mode symbols with normative inter symbols and contexts.
    rows=[]
    for row,cdf in dc.symbol_rows(qs):
        if row["field"]=="uv_mode":
            continue
        if row["field"]!="y_mode":
            rows.append((row,cdf));continue
        x,y=row["x"],row["y"]; neighbors=int(x>0)+int(y>0)
        # All coded neighbors are single LAST, GLOBALMV; no temporal scan.
        refctx=2 if neighbors else 1
        newctx=(0,3,5)[neighbors]
        for field,s,c,ctx in [
            ("is_inter",1,806,0),
            ("single_ref_p1",0,SINGLE_REF[refctx][0],refctx),
            ("single_ref_p3",0,SINGLE_REF[refctx][2],refctx),
            ("single_ref_p4",0,SINGLE_REF[refctx][3],refctx),
            ("new_mv",1,NEW_MV[newctx],newctx),
            ("zero_mv",0,2175,0)]:
            rows.append((dict(x=x,y=y,plane=-1,field=field,symbol=s,context=ctx),(c,32768)))
    return rows

def entropy(rows):
    lo,R,L=0,32768,15
    for row,cdf in rows:
        s=row["symbol"];a=prior.cutoff(R,cdf,s);w=prior.cutoff(R,cdf,s-1)-a
        need(w>0,"interval")
        k=16-w.bit_length();lo=(lo+a)<<k;R=w<<k;L+=k
        row.update(renorm=k,range=R,loaded_bits=L)
    p=lo+(16383-lo)%32768;need(p<lo+R and p<1<<L,"representative")
    raw=((1<<L)-1)^p;data=(raw<<((-L)%8)).to_bytes((L+7)//8,"big")
    need(2<=len(data)<=2048,"tile cap")
    stream=int.from_bytes(data,"big");total=len(data)*8;pos=15;R=32768;v=32767^(stream>>(total-15))
    for row,cdf in rows:
        s=next(i for i in range(len(cdf)) if v>=prior.cutoff(R,cdf,i))
        need(s==row["symbol"],"replay symbol")
        lower=prior.cutoff(R,cdf,s);R=prior.cutoff(R,cdf,s-1)-lower;v-=lower;k=16-R.bit_length()
        R<<=k;need(pos+k<=total,"read bounds")
        new=(stream>>(total-pos-k))&((1<<k)-1);pos+=k;v=new^(((v+1)<<k)-1)
        need(0<=v<R and R==row["range"] and pos==row["loaded_bits"],"replay interval")
    end=pos-15;need(stream&((1<<(total-end))-1)==1<<(total-end-1),"termination")
    return prior.obu(4,data),dict(symbols=[r for r,_ in rows],payload_bytes=len(data),loaded_bits=pos,trailing_bit_position=end)

# Unique normative DC residuals, retaining smallest absolute coefficient for ties.
LEVELS={}
for n in (32,64):
    d={}
    for q,r in dc.LEVELS[n]:
        if r not in d or (abs(q),q)<(abs(d[r]),d[r]):d[r]=q
    LEVELS[n]=sorted(d.items())

def inter_frame(raw,reference,index,backend=None,native_score=None):
    start=time.monotonic()
    need(len(raw)==len(reference)==FRAME,"frame length")
    sizes=(W*H,W*H//4,W*H//4);out=bytearray(FRAME);qs=[];blocks=[];selected=[]
    for by in range(4):
        for bx in range(3):
            qv=[];planes=[]
            for plane,n in enumerate((64,32,32)):
                w=W if plane==0 else W//2;offset=sum(sizes[:plane])
                offsets=[offset+(by*n+j)*w+bx*n for j in range(n)]
                src=[v for pos in offsets for v in raw[pos:pos+n]]
                pred=[v for pos in offsets for v in reference[pos:pos+n]]
                avg=sum(a-b for a,b in zip(src,pred))/len(src)
                levels=LEVELS[n];j=bisect_left(levels,(avg,-10000))
                candidates=set(levels[max(0,j-2):min(len(levels),j+3)]+[(0,0)])
                # bounded deterministic proposal, exact reconstruction of chosen candidate.
                best=(min((sum((a-dc.clip(b+r,0,255))**2 for a,b in zip(src,pred)),abs(q),q,r)
                         for r,q in candidates) if native_score is None else native_score(n,src,pred,candidates))
                _,_,q,r=best
                coeff=[0]*1024;coeff[0]=q
                desc=dict(size=n,qindex=128,ordinal=index*36+(by*3+bx)*3+plane,
                          coeff=coeff,prediction=pred)
                selected.append((desc,r,offsets))
                qv.append(q);planes.append(dict(plane=plane,q=q,sse=best[0],prediction_sha256=sha(bytes(pred))))
            qs.append(qv);blocks.append(dict(x=bx,y=by,planes=planes))
    proposal_ms=(time.monotonic()-start)*1000
    t=time.monotonic()
    descriptors=[a[0] for a in selected]
    results=([inverse.inverse(a) for a in descriptors] if backend is None
             else backend.inverse_batch(index,descriptors))
    need(len(results)==36,"inverse batch count")
    inverse_ms=(time.monotonic()-t)*1000
    t=time.monotonic()
    for (desc,r,offsets),v in zip(selected,results):
        n=desc["size"];pred=desc["prediction"]
        need(v.get("status")=="OK" and v.get("ordinal")==desc["ordinal"],"inverse status/ordinal")
        recon=v["recon"]
        need(recon==[dc.clip(b+r,0,255) for b in pred],"DC exact inverse mismatch")
        need(v["residual"]==[r]*(n*n) and len(v["dequant"])==1024,"inverse residual shape/parity")
        q=desc["coeff"][0]
        deq=dc.clip((-1 if q<0 else 1)*((abs(q*140)&0xffffff)//(2 if n==32 else 4)),-32768,32767)
        need(v["dequant"]==[deq]+[0]*1023,"inverse dequant parity")
        for k,pos in enumerate(offsets):out[pos:pos+n]=bytes(recon[k*n:(k+1)*n])
    reconstruction_ms=(time.monotonic()-t)*1000
    t=time.monotonic()
    tile,ledger=entropy(inter_symbols(qs))
    return tile,bytes(out),dict(blocks=blocks,tile=ledger,reference_sha256=sha(reference),
        inverse_phase_ms=dict(proposal=proposal_ms,inverse=inverse_ms,reconstruction=reconstruction_ms,
                              entropy=(time.monotonic()-t)*1000))

def encode(raw,keyframes=(0,)):
    need(type(raw) is bytes and len(raw)%FRAME==0 and 2<=len(raw)//FRAME<=4,"unsupported frame count")
    n=len(raw)//FRAME
    need(type(keyframes) in (tuple,list) and keyframes and keyframes[0]==0 and
         list(keyframes)==sorted(set(keyframes)) and all(type(i) is int and 0<=i<n for i in keyframes),"invalid explicit keyframe schedule")
    seq,sl=prior.seq();kh,khl=prior.header();ih,ihl=inter_header()
    state=ReferenceChain();packets=[];frames=[];recon=[];related=[]
    for i in range(n):
        src=raw[i*FRAME:(i+1)*FRAME];key=i in keyframes
        if key:
            tile,y,l=dc.encode_frame(src);h=kh
        else:
            ref=state.get(i,state.generation);tile,y,l=inter_frame(src,ref,i);h=ih
        packet=prior.obu(2,b"")+(seq if i==0 else b"")+h+tile
        related.append(len(h)+len(tile));packets.append(packet)
        slots=state.publish(i,key,y);recon.append(y)
        frames.append(dict(index=i,key=key,generation=state.generation,slots=slots,recon_sha256=sha(y),**l))
    # Reuse E02 timing calculation only for its scalar bounds; replace the
    # all-key slot ledger with actual inter reference occupancy.
    level=dc.timing(packets,related)
    for row,f in zip(level["frames"],frames):row["decoder_refs"]=f["slots"]
    ivf=struct.pack("<4sHH4sHHIIII",b"DKIF",0,32,b"AV01",W,H,30,1,n,0)
    for i,p in enumerate(packets):ivf+=struct.pack("<IQ",len(p),i)+p
    y=b"".join(recon)
    return ivf,y,dict(spec=SPEC,sequence=sl,key_header=khl,inter_header=ihl,frames=frames,level=level,
                      input_sha256=sha(raw),ivf_sha256=sha(ivf),recon_sha256=sha(y))
