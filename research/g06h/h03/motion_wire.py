"""Actual H03 single-LAST integer-motion AC inter, CPU search first."""
import ctypes as C
import itertools
import math
import time
import struct
from bisect import bisect_left
import ac_wire as ac
import inter_wire as inter
import dc_wire as dc
import mv_contract as mv

def rate(cdf,s):
    return -math.log2((cdf[s]-(cdf[s-1] if s else 0))/32768.0)

class MotionEncoder:
    def __init__(self,library=None,search_provider=None,fast_anchor=False,compact=False,radius=16,rd_zero=False,half=False):
        ac.need((library is None)!=(search_provider is None),"choose exactly one motion backend")
        ac.need(radius in (16,32),"search radius")
        ac.need(not half or not hasattr(search_provider,"prepare") or getattr(search_provider,"half",False),"half-pel batch backend required")
        self.half=half;self.rd_zero=rd_zero;self.radius=radius;self.search_provider=search_provider;self.search_metrics=[];self.fast_anchor=fast_anchor;self.compact=compact
        if search_provider is not None:return
        self.lib=C.CDLL(str(library))
        self.search=self.lib.search_hier32 if radius==32 else self.lib.search_top2
        self.search.argtypes=[C.c_void_p,C.c_void_p,C.c_int,C.c_int,C.c_int,C.POINTER(C.c_int64)]
        self.search.restype=C.c_int

    def candidates(self,raw,ref,geometry=(192,256)):
        runtime=getattr(self,"operation_runtime",None)
        if runtime is not None:
            return runtime.call("motion_search","cpu.motion" if self.search_provider is None else "cuda.motion",
                                self._candidates,raw,ref,geometry,owner=self.search_provider)
        return self._candidates(raw,ref,geometry)

    def _candidates(self,raw,ref,geometry):
        w,h=geometry;cols,rows=w//64,h//64;count_blocks=cols*rows
        ac.need(geometry in ((192,256),(640,384),(1920,1088)),"motion geometry")
        ac.need(type(raw) is bytes and type(ref) is bytes and len(raw)==len(ref)==w*h*3//2,"motion input")
        t=time.perf_counter()
        if self.search_provider is None:
            a=C.create_string_buffer(raw);b=C.create_string_buffer(ref);out=(C.c_int64*(6*count_blocks))()
            ac.need(self.search(a,b,w,h,self.radius,out)==0,"native motion search failed")
            data=bytes(out)
        else:data=self.search_provider(raw,ref,geometry)
        ac.need(type(data) is bytes and len(data)==48*count_blocks,"motion output length")
        self.search_metrics.append(dict(wall_ms=(time.perf_counter()-t)*1000,
            source_sha256=inter.sha(raw),reference_sha256=inter.sha(ref),output_sha256=inter.sha(data)))
        out=struct.unpack("<"+"q"*(6*count_blocks),data)
        result=[]
        for i in range(count_blocks):
            z,valid,dx,dy,e,count=out[i*6:i*6+6]
            x,y=i%cols,i//cols
            r=self.radius;step=r//8
            expected=(1+min(r,64*x)//step+min(r,w-64*(x+1))//step)*(1+min(r,64*y)//step+min(r,h-64*(y+1))//step)
            ac.need(0<=z<=399513600 and valid==int(expected>1) and count==expected,"motion count/zero")
            m=(8*dy,8*dx)
            if valid:ac.need(m!=mv.ZERO and mv.legal(m,x,y,w,h,self.radius) and 0<=e<=399513600,"motion nonzero")
            else:ac.need((m,e)==(mv.ZERO,-1),"motion sentinel")
            result.append((mv.ZERO,m) if valid else (mv.ZERO,))
        return result

    def plane_candidates(self,native,src,pred,n,p,bx,by,index,above,left,ad,ld,geometry,visible_h4=None):
        cols,rows=geometry[0]//64,geometry[1]//64
        avg=sum(a-b for a,b in zip(src,pred))/len(src)
        levels=getattr(native,"inter_levels",inter.LEVELS)[n];j=bisect_left(levels,(avg,-10000))
        pairs=set(levels[max(0,j-2):min(len(levels),j+3)]+[(0,0)])
        ordinal=index*(cols*rows*3)+(by*cols+bx)*3+p
        def desc(v):return dict(size=n,qindex=getattr(native,"qindex",128),ordinal=ordinal,coeff=v,prediction=pred)
        if self.fast_anchor:
            err,q,rec,full=native.inter_anchor(n,src,pred,pairs)
            anchor=[q]+[0]*1023
            base=dict(status="OK",ordinal=ordinal,recon=rec)
        else:
            err,_,q,r=native.inter_score(n,src,pred,pairs)
            anchor=[q]+[0]*1023
            base=native.candidates([desc(anchor)])[0]
            ac.need(base["status"]=="OK" and base["ordinal"]==ordinal,"DC result")
            ac.need(base["recon"]==[dc.clip(a+r,0,255) for a in pred] and native.sse(n,src,base["recon"])==err,"DC parity")
            full=native.project_coeff(n,src,base["recon"],q)
        short=[0]*1024
        for pos in ac.SCAN[:5]:short[pos]=full[pos]
        vectors=[]
        for v in (short,full):
            if v!=anchor and v not in vectors:vectors.append(v)
        results=(native.sparse_recon(n,src,pred,vectors,ordinal) if self.compact else native.candidates([desc(v) for v in vectors])) if vectors else []
        ac.need(len(results)==len(vectors),"candidate count")
        choices=[]
        for v,o in zip([anchor]+vectors,[base]+results):
            ac.need(o["ordinal"]==ordinal and o["status"] in ("OK","NONCONFORMING_ARITHMETIC"),"candidate result")
            if o["status"]!="OK":continue
            s=err if self.fast_anchor and v==anchor else o["sse"] if "sse" in o else native.sse(n,src,o["recon"])
            if s>err:continue
            bits=ac.estimate_txb_bits(v,p,bx,by,index,above,left,ad,ld,visible_h4)
            choices.append(dict(coeff=v,nonzero=any(v[pos] for pos in ac.SCAN),coeff_key=tuple(v[pos] for pos in sorted(ac.SCAN)),sse=s,bits=bits,recon=o["recon"],size=n,plane=p,
                dc_q=q,sse_dc=err,prediction_sha256=inter.sha(bytes(pred))))
        ac.need(choices,"no conforming residual")
        return choices

    def frame(self,raw,reference,index,native,visible_height=None):
        geometry=native.geometry;width,height=geometry;cols,rows_count=width//64,height//64
        ac.need(geometry in ((192,256),(640,384),(1920,1088)),"motion profile")
        ac.need(visible_height is None or (geometry==(1920,1088) and visible_height==1080),"visible motion height")
        candidates=self.candidates(raw,reference,geometry)
        if self.half:
            from subpel import refine
            candidates=[(mv.ZERO,refine(native,raw,reference,geometry,i%cols,i//cols,c[1],self.radius,visible_height)) if len(c)==2 else c for i,c in enumerate(candidates)]
        batch=None
        if hasattr(self.search_provider,"prepare"):
            args=(candidates,visible_height) if self.half else (candidates,)
            runtime=getattr(self,"operation_runtime",None)
            batch=runtime.call("motion_batch","cuda.batch",self.search_provider.prepare,*args,owner=self.search_provider) if runtime is not None else self.search_provider.prepare(*args)
        rows=[];blocks=[];out=bytearray(width*height*3//2);committed={}
        above=[[0]*cols for _ in range(3)];ad=[[0]*cols for _ in range(3)];askip=[0]*cols
        for by in range(rows_count):
            left=[0]*3;ld=[0]*3;lskip=0
            for bx in range(cols):
                info=mv.stack(committed,bx,by,geometry,ordered_local=True,radius=self.radius,half=self.half);sc=askip[bx]+lskip
                best=None
                for mode_index,vector in enumerate(candidates[by*cols+bx]):
                    mode_rows=mv.mode_symbols(info,vector)
                    mode_bits=sum(rate(r["cdf"],r["value"]) for r in mode_rows)
                    planes=[];offsets_all=[]
                    for p,n in enumerate((64,32,32)):
                        w=width if p==0 else width//2;off=(0,width*height,width*height*5//4)[p]
                        scale=1 if p==0 else 2
                        visible_h4=min(n,visible_height//scale-by*n)//4 if visible_height is not None else None
                        dx,dy=vector[1]//(8*scale),vector[0]//(8*scale)
                        offsets=[off+(by*n+j)*w+bx*n for j in range(n)]
                        if batch is None:
                            src=[v for i in offsets for v in raw[i:i+n]]
                            pred=native.predict_subpel(reference,geometry,p,bx,by,vector,visible_height) if self.half else [v for i in offsets for v in reference[i+dy*w+dx:i+dy*w+dx+n]]
                            planes.append(self.plane_candidates(native,src,pred,n,p,bx,by,index,above,left,ad,ld,geometry,visible_h4))
                        else:
                            pred=(self.search_provider.prediction(by*cols+bx,mode_index,p,n) if self.half else b"".join(reference[i+dy*w+dx:i+dy*w+dx+n] for i in offsets))
                            records=self.search_provider.plane(batch,by*cols+bx,mode_index,p,n)
                            err=records[0][1];q=records[0][0][0];choices=[]
                            for v,s,recon in records:
                                if s is None or s>err:continue
                                bits=ac.estimate_txb_bits(v,p,bx,by,index,above,left,ad,ld,visible_h4)
                                choices.append(dict(coeff=v,nonzero=any(v[pos] for pos in ac.SCAN),
                                    coeff_key=tuple(v[pos] for pos in sorted(ac.SCAN)),sse=s,bits=bits,recon=recon,
                                    size=n,plane=p,dc_q=q,sse_dc=err,prediction_sha256=inter.sha(pred)))
                            ac.need(choices,"no batch residual")
                            planes.append(choices)
                        if self.rd_zero:
                            choices=planes[-1]
                            if not any(not c["nonzero"] for c in choices):
                                # Zero residual can deliberately have greater SSE than the DC
                                # anchor. Evaluate with the same context and block-level skip cost.
                                zero=[0]*1024
                                zerr=(native.byte_sse(n,src,pred) if batch is None else
                                    self.search_provider.zero_error(batch,by*cols+bx,mode_index,p,n))
                                zbits=ac.estimate_txb_bits(zero,p,bx,by,index,above,left,ad,ld,visible_h4)
                                choices.append(dict(coeff=zero,nonzero=False,coeff_key=(0,)*16,
                                    sse=zerr,bits=zbits,recon=pred,size=n,plane=p,
                                    dc_q=choices[0]["dc_q"],sse_dc=choices[0]["sse_dc"],
                                    prediction_sha256=inter.sha(bytes(pred))))
                        offsets_all.append(offsets)
                    # Evaluate the full block skip and mode cost; coefficient contexts
                    # are separate by plane and depend only on previously committed blocks.
                    for group in itertools.product(*planes):
                        skip=int(not any(c["nonzero"] for c in group))
                        bits=mode_bits+rate(dc.SKIP[sc],skip)+(0 if skip else sum(c["bits"] for c in group))
                        sse=sum(c["sse"] for c in group)
                        key=(sse+getattr(native,"rd_lambda",ac.RD_LAMBDA)*bits,bits,sse,vector,tuple(c["coeff_key"] for c in group))
                        if best is None or key<best[0]:best=(key,vector,mode_rows,skip,group,offsets_all)
                key,vector,mode_rows,skip,group,offsets_all=best
                ac.append_symbol(rows,"partition",0,dc.PART,index,bx,by,-1,0)
                ac.append_symbol(rows,"skip",skip,dc.SKIP[sc],index,bx,by,-1,sc)
                rc=2 if bx or by else 1
                for field,s,c,ctx in [("is_inter",1,806,0),("single_ref_p1",0,inter.SINGLE_REF[rc][0],rc),
                    ("single_ref_p3",0,inter.SINGLE_REF[rc][2],rc),("single_ref_p4",0,inter.SINGLE_REF[rc][3],rc)]:
                    ac.append_symbol(rows,field,s,(c,32768),index,bx,by,-1,ctx)
                for r in mode_rows:
                    ctx=r["context"]
                    ac.append_symbol(rows,r["field"],r["value"],r["cdf"],index,bx,by,-1,ctx if type(ctx) is int else ctx[1])
                askip[bx]=lskip=skip;txb=[];reports=[]
                for p,(c,offsets) in enumerate(zip(group,offsets_all)):
                    n=c["size"];v=c["coeff"]
                    ac.validate_coeff(v)
                    for j,i in enumerate(offsets):out[i:i+n]=bytes(c["recon"][j*n:(j+1)*n])
                    if skip:above[p][bx]=left[p]=ad[p][bx]=ld[p]=0
                    else:txb.append(dict(plane=p,**ac.encode_txb(v,p,bx,by,index,above,left,ad,ld,rows,
                        min(n,visible_height//(1 if p==0 else 2)-by*n)//4 if visible_height is not None else None)))
                    reports.append(dict(plane=p,size=n,nonzero=[[pos,v[pos]] for pos in ac.SCAN if v[pos]],
                        sse=c["sse"],prediction_sha256=c["prediction_sha256"]))
                mode="GLOBALMV" if vector==mv.ZERO else "NEWMV"
                committed[bx,by]=(mode,vector)
                blocks.append(dict(x=bx,y=by,mode=mode,mv=list(vector),pred_mv=list(info["pred"]),
                    new_ctx=info["new_ctx"],drl_ctx=info["drl"][0] if info["num"]>1 else None,
                    skip=skip,skip_context=sc,planes=reports,txb=txb))
        ac.need(len(rows)<=cols*rows_count*878,"motion symbol cap")
        tile,ledger=ac.entropy(rows,geometry,motion=True)
        return tile,bytes(out),dict(blocks=blocks,tile=ledger,reference_sha256=inter.sha(reference))
