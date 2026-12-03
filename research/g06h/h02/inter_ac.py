"""H02 actual identity-LAST AC inter, fixed admitted profile only."""
from bisect import bisect_left
import ac_wire as ac
import inter_wire as inter
import dc_wire as dc

def frame(raw,reference,index,native,geometry=(192,256)):
    inter.need(geometry in ((192,256),(640,384)),"inter geometry")
    width,height=geometry;cols,rows_count=width//64,height//64;frame_bytes=width*height*3//2
    inter.need(type(raw) is bytes and type(reference) is bytes and len(raw)==len(reference)==frame_bytes,"frame domain")
    inter.need(native is not None,"explicit native CPU backend required")
    rows=[];blocks=[];out=bytearray(frame_bytes)
    above=[[0]*cols for _ in range(3)];ad=[[0]*cols for _ in range(3)];askip=[0]*cols
    for by in range(rows_count):
        left=[0]*3;ld=[0]*3;lskip=0
        for bx in range(cols):
            chosen=[]
            for p,n in enumerate((64,32,32)):
                w=width if p==0 else width//2
                off=(0,width*height,width*height*5//4)[p]
                offsets=[off+(by*n+j)*w+bx*n for j in range(n)]
                src=[v for i in offsets for v in raw[i:i+n]]
                pred=[v for i in offsets for v in reference[i:i+n]]
                avg=sum(a-b for a,b in zip(src,pred))/len(src)
                levels=inter.LEVELS[n];j=bisect_left(levels,(avg,-10000))
                pairs=set(levels[max(0,j-2):min(len(levels),j+3)]+[(0,0)])
                err,_,q,r=native.inter_score(n,src,pred,pairs)
                anchor=[q]+[0]*1023
                ordinal=index*(cols*rows_count*3)+(by*cols+bx)*3+p
                def desc(v):return dict(size=n,qindex=128,ordinal=ordinal,coeff=v,prediction=pred)
                dcres=native.candidates([desc(anchor)])[0]
                ac.need(dcres["status"]=="OK" and dcres["ordinal"]==ordinal,"DC status")
                ac.need(dcres["recon"]==[dc.clip(a+r,0,255) for a in pred] and native.sse(n,src,dcres["recon"])==err,"DC parity")
                full=native.project_coeff(n,src,dcres["recon"],q)
                short=[0]*1024
                for pos in ac.SCAN[:5]:short[pos]=full[pos]
                vectors=[]
                for v in (short,full):
                    if v!=anchor and v not in vectors:vectors.append(v)
                results=native.candidates([desc(v) for v in vectors]) if vectors else []
                ac.need(len(results)==len(vectors),"candidate count")
                candidates=[];rejected=0
                for v,o in zip([anchor]+vectors,[dcres]+results):
                    ac.need(o["ordinal"]==ordinal and o["status"] in ("OK","NONCONFORMING_ARITHMETIC"),"candidate status")
                    if o["status"]=="NONCONFORMING_ARITHMETIC":
                        rejected+=1;continue
                    s=native.sse(n,src,o["recon"])
                    if s>err:continue
                    bits=ac.estimate_txb_bits(v,p,bx,by,index,above,left,ad,ld)
                    candidates.append((s+ac.RD_LAMBDA*bits,bits,s,tuple(v),o))
                _,bits,s,v,o=min(candidates,key=lambda c:c[:4])
                coeff=list(v);ac.validate_coeff(coeff)
                for k,off2 in enumerate(offsets):out[off2:off2+n]=bytes(o["recon"][k*n:(k+1)*n])
                chosen.append((coeff,dict(plane=p,size=n,dc_q=q,nonzero=[[pos,coeff[pos]] for pos in ac.SCAN if coeff[pos]],
                    eob=max((i+1 for i,pos in enumerate(ac.SCAN) if coeff[pos]),default=0),
                    sse_dc=err,sse=s,estimated_txb_bits=bits,rejected_mixed=rejected,prediction_sha256=inter.sha(bytes(pred)))))
            skip=int(not any(any(v) for v,_ in chosen));sc=askip[bx]+lskip
            ac.append_symbol(rows,"partition",0,dc.PART,index,bx,by,-1,0)
            ac.append_symbol(rows,"skip",skip,dc.SKIP[sc],index,bx,by,-1,sc)
            neighbors=int(bx>0)+int(by>0);rc=2 if neighbors else 1;nc=(0,3,5)[neighbors]
            for field,s,c,ctx in [("is_inter",1,806,0),("single_ref_p1",0,inter.SINGLE_REF[rc][0],rc),
                ("single_ref_p3",0,inter.SINGLE_REF[rc][2],rc),("single_ref_p4",0,inter.SINGLE_REF[rc][3],rc),
                ("new_mv",1,inter.NEW_MV[nc],nc),("zero_mv",0,2175,0)]:
                ac.append_symbol(rows,field,s,(c,32768),index,bx,by,-1,ctx)
            askip[bx]=lskip=skip;txb=[]
            for p,(v,_) in enumerate(chosen):
                if skip:above[p][bx]=left[p]=ad[p][bx]=ld[p]=0
                else:txb.append(dict(plane=p,**ac.encode_txb(v,p,bx,by,index,above,left,ad,ld,rows)))
            blocks.append(dict(x=bx,y=by,skip=skip,skip_context=sc,planes=[d for _,d in chosen],txb=txb))
    ac.need(len(rows)<=cols*rows_count*(3*285+8),"H02 conservative symbol cap")
    tile,ledger=ac.entropy(rows,geometry)
    return tile,bytes(out),dict(blocks=blocks,tile=ledger,reference_sha256=inter.sha(reference))
