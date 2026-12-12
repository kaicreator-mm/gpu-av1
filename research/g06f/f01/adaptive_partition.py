"""Key-frame 64/32 square partition RDO; aligned YUV420, DC/DCT_DCT."""
import itertools,json,math,hashlib
from bisect import bisect_left
import inter_wire as inter
import mv_contract as mv
import partition_mv as pm
from pathlib import Path
import ac_wire as ac
import wire as prior
T=json.loads(Path(__file__).with_name("partition_cdf.json").read_text())
ac.need(T["schema"]=="gpu-av1-partition-cdf-v1" and T["spec_commit"]==ac.CDF["spec_commit"],"CDF pin")
C=ac.CDF
# Same double values and accumulation order as the scalar log2 formula.
RATE_BITS=(float("inf"),)+tuple(-math.log2(w/32768) for w in range(1,32769))
def rate(rows):
    # Preserve Python's sum implementation (including compensated summation
    # on Python 3.12+) and exact per-symbol doubles.
    widths=[cdf[r["symbol"]]-(cdf[r["symbol"]-1] if r["symbol"] else 0) for r,cdf in rows]
    ac.need(min(widths,default=1)>0 and max(widths,default=1)<=32768,"rate probability")
    return sum(map(RATE_BITS.__getitem__,widths))
def add(rows,field,value,cdf,index,x,y,ctx=0):
    ac.append_symbol(rows,field,value,cdf,index,x,y,-1,ctx)
def profile(n,p,a,l,inter_frame=False,sign_weights=None):
    pt=str(int(p!=0));tx=str(n.bit_length()-3)
    ctx=0 if not p else 7+int(any(x[0] or x[1] for x in a))+int(any(x[0] or x[1] for x in l))
    weights=sign_weights if sign_weights is not None else [1]*len(a+l)
    ac.need(len(weights)==len(a+l) and all(w>0 for w in weights),"DC sign weights")
    s=sum(w*((v[1]==2)-(v[1]==1)) for v,w in zip(a+l,weights));sign=1 if s<0 else 2 if s>0 else 0
    if n==16:
        return dict(size=n,skip_ctx=ctx,skip_cdf=T["uv16_skip"][str(ctx)],sign_ctx=sign,eob=T["uv16_eob"],
            extra=T["uv16_extra"],base_eob=T["uv16_base_eob"],base=T["uv16_base"],br=T["uv16_br"],offset=T["offset16"])
    return dict(size=n,skip_ctx=ctx,skip_cdf=T["y32_skip"] if n==32 and not p else C["txb_skip"]["uv_ctx"+str(ctx) if p else "y_ctx0"],
        sign_ctx=sign,**({"tx_type_cdf":T["inter_tx32"]} if inter_frame and n==32 and not p else {}),eob=C["eob_pt_1024"][pt],extra=C["eob_extra"][tx][pt],base_eob=C["coeff_base_eob"][tx][pt],
        base=C["coeff_base"][tx][pt],br=C["coeff_br"][pt])
def tx_rows(v,p,x,y,index,prof):
    a=[[0]*(x+1) for _ in range(3)];l=[0]*3;ad=[[0]*(x+1) for _ in range(3)];ld=[0]*3;rows=[]
    r=ac.encode_txb(v,p,x,y,index,a,l,ad,ld,rows,profile=prof)
    return rows,(r["cul_level"],r["dc_category"])
class Trial:
    def __init__(self,out,cells,g,bx,by,index,visible_height=None):
        self.out=out;self.cells=cells;self.g=g;self.bx=bx;self.by=by;self.index=index
        self.visible_height=visible_height
        self.local={};self.rows=[];self.leaves=[];self.sse=0
        self.planes=[bytearray(n*n) for n in (64,32,32)]
    def cell(self,x,y):
        if x<0 or y<0:return None
        return self.local.get((x,y),self.cells.get((x,y)))
    def partition(self,x,y,size,value):
        a=self.cell(x,y-1);l=self.cell(x-1,y)
        ctx=int(a is not None and a[0]<size)+2*int(l is not None and l[0]<size)
        add(self.rows,"partition",value,T["partition"][str(size)][ctx],self.index,x,y,ctx)
    def edge(self,p,x,y):
        n=64 if not p else 32;w=self.g[0] if not p else self.g[0]//2
        ox=self.bx*n;oy=self.by*n
        if ox<=x<ox+n and oy<=y<oy+n:
            s=1 if not p else 2
            ac.need(self.cell(x*s//32,y*s//32) is not None,"uncommitted intra sample")
            return self.planes[p][(y-oy)*n+x-ox]
        return self.out[p][y*w+x]
    def prediction(self,p,x,y,n):
        vh=self.visible_height//(1 if p==0 else 2) if self.visible_height is not None else None
        side=([self.edge(p,x+i,y-1) for i in range(n)] if y else [])+([self.edge(p,x-1,min(y+i,vh-1) if vh is not None else y+i) for i in range(n)] if x else [])
        return (sum(side)+len(side)//2)//len(side) if side else 128
    def contexts(self,p,x,y,k):
        def pair(c):return c[2][p] if c is not None else (0,0)
        return [pair(self.cell(x+i,y-1)) for i in range(k)],[pair(self.cell(x-1,y+i)) for i in range(k)]
    def coeff_profile(self,p,x,y,size,inter_frame=False):
        k=size//32;n=size if not p else size//2
        a,l=self.contexts(p,x,y,k)
        weights=None
        if self.visible_height is not None:
            step=32 if not p else 16;vh=self.visible_height if not p else self.visible_height//2
            # Above covers the full width. Left covers only visible 4x4 rows.
            weights=[step//4]*k+[min(step,vh-(y+j)*step)//4 for j in range(k)]
        return profile(n,p,a,l,inter_frame,weights)
    def commit_leaf(self,x,y,size,skip,group,contexts,vector=mv.ZERO,tx_select=False):
        k=size//32
        for j in range(k):
            for i in range(k):
                ac.need((x+i,y+j) not in self.local,"overlap")
                ctx=list(contexts)
                split=group[0].get("subcontexts")
                if split is not None:ctx[0]=split[j*2+i]
                self.local[x+i,y+j]=(size,skip,ctx,vector,32 if split is not None else size) if tx_select else (size,skip,contexts,vector)
                if tx_select==2:
                    grid=group[0].get("grid")
                    small=[grid[(2*(x+i)+u,2*(y+j)+v)] if grid is not None else (size,contexts[0]) for v in range(2) for u in range(2)]
                    self.local[x+i,y+j]=(size,skip,ctx,vector,small[0][0],small)
        for p,c in enumerate(group):
            full=64 if not p else 32;n=size if not p else size//2
            ox=(x-self.bx*2)*(full//2);oy=(y-self.by*2)*(full//2)
            for j in range(n):
                start=(oy+j)*full+ox
                self.planes[p][start:start+n]=bytes(c["recon"][j*n:(j+1)*n])
    def commit(self):
        ac.need(len(self.local)==4 and not any(k in self.cells for k in self.local),"incomplete SB")
        self.cells.update(self.local)
        for p,n in enumerate((64,32,32)):
            w=self.g[0] if not p else self.g[0]//2;x=self.bx*n;y=self.by*n
            for j in range(n):
                start=(y+j)*w+x;self.out[p][start:start+n]=self.planes[p][j*n:(j+1)*n]

def prepare_candidates(native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero=False):
    scan=ac.scan_for(n);count=min(n,32)**2
    pixel_sse=getattr(native,"byte_sse",native.sse)
    pairs=None
    byte_pixels=getattr(native,"d01_byte_pixels",False)
    if type(pred) is int:
        prediction=bytes([pred])*(n*n) if byte_pixels else [pred]*(n*n)
    else:
        prediction=bytes(pred) if byte_pixels else list(pred);levels=native.inter_table(n)
        j=bisect_left(levels,((sum(src)-sum(prediction))/len(src),-10000))
        pairs=set(levels[max(0,j-2):j+3]+[(0,0)])
    fused=getattr(native,"adaptive_anchor",None)
    if fused:
        err,q,rec,full=fused(n,src,pred if pairs is None else prediction,pairs,ordinal)
        base=dict(status="OK",ordinal=ordinal,recon=rec,sse=err)
    else:
        if pairs is None:q=native.select_dc(n,src,pred)
        else:_,_,q,_=native.inter_score(n,src,prediction,pairs)
        v=[0]*count;v[0]=q
        base=native.candidates([dict(size=n,qindex=native.qindex,ordinal=ordinal,coeff=v,prediction=prediction)])[0]
        ac.need(base["status"]=="OK","DC reconstruction")
        err=pixel_sse(n,src,base["recon"])
        full=native.project_coeff(n,src,base["recon"],q)
    fused_portfolio=globals().get("d01_portfolio") if byte_pixels else None
    if fused_portfolio is not None:anchor,vectors=fused_portfolio(full,n,q)
    else:
        anchor=[0]*count;anchor[0]=q
        short=[0]*count
        for pos in scan[:5]:short[pos]=full[pos]
        vectors=[]
        for v in (short,full):
            if v!=anchor and v not in vectors:vectors.append(v)
    return dict(src=src,prediction=prediction,n=n,p=p,x=x,y=y,index=index,ordinal=ordinal,prof=prof,rd_zero=rd_zero,
                anchor=anchor,base=base,vectors=vectors,err=err,q=q,scan=scan,count=count)

def finish_candidates(native,prepared,results):
    src,prediction,n,p,x,y,index,ordinal,prof,rd_zero,anchor,base,vectors,err,q,scan,count=(
        prepared[k] for k in ("src","prediction","n","p","x","y","index","ordinal","prof","rd_zero","anchor","base","vectors","err","q","scan","count"))
    pixel_sse=getattr(native,"byte_sse",native.sse)
    ac.need(len(results)==len(vectors),"candidate count")
    choices=[]
    metadata=getattr(native,"d01_leaf_metadata",None)
    order=sorted(scan) if metadata is not None else None
    for v,o in zip([anchor]+vectors,[base]+results):
        ac.need(o["ordinal"]==ordinal and o["status"] in ("OK","NONCONFORMING_ARITHMETIC"),"candidate status")
        if o["status"]!="OK":continue
        s=o["sse"] if "sse" in o else err if o is base else pixel_sse(n,src,o["recon"])
        if s>err:continue
        rows,ctx=tx_rows(v,p,x,y,index,prof)
        key=tuple(v[pos] for pos in (order if order is not None else sorted(scan)))
        # In this route the full anchor is validated before portfolio
        # construction; anchor and short are derived from that exact prefix.
        nonzero=any(key) if metadata is not None else any(v)
        if metadata is not None:
            metadata["prefix_checks"]+=1
            metadata["dense_positions_avoided"]+=len(v)-len(key)
        choices.append(dict(coeff=v,recon=o["recon"],sse=s,bits=rate(rows),rows=rows,context=ctx,
            nonzero=nonzero,key=key,dc_q=q,sse_dc=err))
    if rd_zero and not any(not c["nonzero"] for c in choices):
        v=[0]*count;rows,ctx=tx_rows(v,p,x,y,index,prof)
        choices.append(dict(coeff=v,recon=prediction,sse=pixel_sse(n,src,prediction),bits=rate(rows),
            rows=rows,context=ctx,nonzero=False,key=(0,)*16,dc_q=q,sse_dc=err))
    ac.need(choices,"no residual candidate")
    return choices

def candidates(native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero=False):
    a=prepare_candidates(native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero)
    compact=getattr(native,"score_candidates",None)
    vectors=a["vectors"];prediction=a["prediction"]
    results=(compact(n,src,prediction,vectors,ordinal) if compact else native.candidates(
        [dict(size=n,qindex=native.qindex,ordinal=ordinal,coeff=v,prediction=prediction) for v in vectors])) if vectors else []
    return finish_candidates(native,a,results)


def inter_mode_rows(x,y,index,info=None,vector=mv.ZERO,radius=16,half=False):
    # All already decoded blocks in this frame are single-LAST GLOBALMV.
    # Immediate above and left matches determine NewMvContext (0/3/5).
    rc=2 if x or y else 1;nc=(0,3,5)[int(x>0)+int(y>0)]
    rows=[]
    add(rows,"is_inter",1,(806,32768),index,x,y)
    for name,k in (("single_ref_p1",0),("single_ref_p3",2),("single_ref_p4",3)):
        add(rows,name,0,(inter.SINGLE_REF[rc][k],32768),index,x,y,rc)
    if info is None:
        add(rows,"new_mv",1,(mv.NEW[nc],32768),index,x,y,nc)
        add(rows,"zero_mv",0,(2175,32768),index,x,y)
    else:
        for r in pm.symbols(info,vector,radius,half):
            add(rows,r["field"],r["value"],r["cdf"],index,x,y,r["context"] if type(r["context"]) is int else r["context"][1])
    return rows

def reference_prediction(ref,g,p,x,y,n,vector=mv.ZERO,*,byte_pixels=False):
    w,h=g;pw=w if not p else w//2;off=(0,w*h,w*h*5//4)[p]
    scale=1 if not p else 2
    x+=vector[1]//(8*scale);y+=vector[0]//(8*scale)
    if byte_pixels:return b"".join(ref[off+(y+j)*pw+x:off+(y+j)*pw+x+n] for j in range(n))
    return [v for j in range(n) for v in ref[off+(y+j)*pw+x:off+(y+j)*pw+x+n]]

def tx_split_rows(t,x,y,size,split):
    """Inter square transform tree, root and (when selected) four TX32 leaves."""
    rows=[];local={}
    def neighbor(a,b):
        if (a,b) in local:return local[a,b]
        c=t.cell(a,b)
        return 64 if c is None else c[0] if c[1] or len(c)==4 else c[4]
    def emit(a,b,n,v):
        ctx=(3 if n!=size else 0)+(0 if size==64 else 6)+int(neighbor(a,b-1)<n)+int(neighbor(a-1,b)<n)
        add(rows,"txfm_split",v,T["tx_split"][ctx],t.index,a,b,ctx)
        if not v:
            for j in range(n//32):
                for i in range(n//32):local[a+i,b+j]=n
    emit(x,y,size,int(split))
    if split:
        ac.need(size==64,"TX split profile")
        for j in range(2):
            for i in range(2):emit(x+i,y+j,32,0)
    return rows

def read_tx_split(e,t,x,y,size):
    # Root context from the identical committed neighbor rule; children are
    # restricted to TX32, and every emitted child flag must be zero.
    root=tx_split_rows(t,x,y,size,False)[0][1]
    split=e.read(root)
    if split:
        ac.need(size==64,"TX split profile")
        for r,cdf in tx_split_rows(t,x,y,size,True)[1:]:e.expect(cdf,r["symbol"])
    return bool(split)

def sub_profile(a,l,sign_weights=None):
    top=a[0][0];left=l[0][0]
    ctx=1 if not (top or left) else 2+int(max(top,left)>3) if not (top and left) else 4 if max(top,left)<=3 else 5 if min(top,left)<=3 else 6
    return dict(profile(32,0,a,l,True,sign_weights),skip_ctx=ctx,skip_cdf=T["y32_sub_skip"][str(ctx)])

def sub_contexts(t,x,y,local):
    def get(a,b):
        if (a,b) in local:return local[a,b]
        c=t.cell(a,b)
        return c[2][0] if c is not None else (0,0)
    return [get(x,y-1)],[get(x-1,y)]

def sub_sign_weights(t,y):
    # TX32 covers 8 4x4 columns; the bottom TX32 has 6 visible rows.
    return None if t.visible_height is None else [8,min(32,t.visible_height-y*32)//4]

def sub_tx_profile(t,x,y,local):
    return sub_profile(*sub_contexts(t,x,y,local),sub_sign_weights(t,y))

def quadrant(v,i,j):
    return [a for r in range(32) for a in v[(j*32+r)*64+i*32:(j*32+r)*64+i*32+32]]

def combine_subs(parts):
    out=[0]*4096
    for k,c in enumerate(parts):
        i=k%2;j=k//2
        for r in range(32):out[(j*32+r)*64+i*32:(j*32+r)*64+i*32+32]=c["recon"][r*32:(r+1)*32]
    return out

def split_luma(t,native,samples,pred,x,y,ordinal):
    local={};parts=[]
    for j in range(2):
        for i in range(2):
            a,b=x+i,y+j
            prof=sub_tx_profile(t,a,b,local)
            choices=candidates(native,quadrant(samples,i,j),quadrant(pred,i,j),32,0,a,b,t.index,ordinal,prof,True)
            c=min(choices,key=lambda c:(c["sse"]+native.rd_lambda*c["bits"],c["bits"],c["sse"],c["key"]))
            local[a,b]=c["context"];parts.append(c)
    return dict(recon=combine_subs(parts),sse=sum(c["sse"] for c in parts),bits=sum(c["bits"] for c in parts),
        rows=[r for c in parts for r in c["rows"]],context=(0,0),subcontexts=[c["context"] for c in parts],
        nonzero=any(c["nonzero"] for c in parts),key=tuple(v for c in parts for v in c["key"]),
        dc_q=0,sse_dc=sum(c["sse_dc"] for c in parts),subparts=parts)

class TreeRateDelta:
    """Reuse only immutable syntax cost inside one prediction evaluation.

    Candidate objects are retained until scoring finishes; ids cannot be reused.
    Neither causal coefficient rows nor final RDO decisions are cached.
    """
    def __init__(self,root_rows):
        self.root=rate(root_rows)
        self.cache={}
    def __call__(self,candidate):
        k=id(candidate)
        if k not in self.cache:
            self.cache[k]=(candidate,rate(candidate["tree_rows"])-self.root)
        return self.cache[k][1]

def motion_sse_portfolio(vectors,scores):
    """Lossy preselection, not an RD lower bound. Keep GLOBALMV and one NEWMV."""
    unique=list(dict.fromkeys(vectors))
    ac.need(unique and unique[0]==mv.ZERO,"motion portfolio zero")
    nonzero=unique[1:]
    ac.need(all(v in scores for v in nonzero),"motion portfolio missing SSE")
    return [mv.ZERO]+([min(nonzero,key=lambda v:(scores[v],abs(v[0])+abs(v[1]),v))] if nonzero else [])

def distinct_motion_trials(vectors):
    """Retain first occurrence; identical vector in one leaf has identical inputs."""
    ac.need(1<=len(vectors)<=3 and all(type(v) is tuple and len(v)==2 and all(type(x) is int for x in v) for v in vectors),"motion dedup domain")
    return list(dict.fromkeys(vectors))

def leaf_plane_snapshot(t,src,x,y,size,inter_frame):
    """Read once before the first independent motion trial; no context commit."""
    result=[];w=t.g[0]
    for p in range(3):
        n=size if not p else size//2;pw=w if not p else w//2
        px=x*(32 if not p else 16);py=y*(32 if not p else 16)
        samples=b"".join(src[p][(py+j)*pw+px:(py+j)*pw+px+n] for j in range(n))
        ac.need(len(samples)==n*n,"leaf source snapshot")
        result.append((samples,t.coeff_profile(p,x,y,size,inter_frame)))
    return tuple(result)

def leaf(t,src,native,x,y,size,reference=None,rd_zero=False,search_raw=None,radius=16,half=False,tx_select=False,intra_tx=False):
    k=size//32;a=t.cell(x,y-1);l=t.cell(x-1,y)
    sc=int(a is not None and a[1])+int(l is not None and l[1])
    w=t.g[0];i=t.index
    ordinal=i*native.blocks_per_frame+(t.by*(w//64)+t.bx)*3
    info=pm.stack(t.cell,x,y,size,t.g,radius) if search_raw is not None else None
    vectors=[mv.ZERO];motion_predictions={}
    motion_prune=getattr(native,"motion_search_stats",None);motion_scores={}
    if info is not None and (t.visible_height is None or y*32+size<=t.visible_height):
        v,_=native.partition_search(search_raw,reference,x,y,size,radius)
        if pm.native_candidate(v,x,y,size,t.g,radius,t.visible_height):vectors.append(v)
        if half:
            from subpel import refine_partition
            refined=refine_partition(native,search_raw,reference,t.g,x,y,size,v,radius,t.visible_height,motion_predictions,motion_scores if motion_prune is not None else None)
            if refined not in vectors and pm.native_candidate(refined,x,y,size,t.g,radius,t.visible_height,True):vectors.append(refined)
    if motion_prune is not None and info is not None:
        motion_prune["leaves"]+=1;motion_prune["full_vectors"]+=len(vectors)
        motion_prune["distinct_vectors"]+=len(set(vectors))
        vectors=motion_sse_portfolio(vectors,motion_scores)
        motion_prune["evaluated_vectors"]+=len(vectors)
        motion_prune["nonzero_evaluated"]+=len(vectors)-1
    motion_stats=getattr(native,"motion_prediction_stats",None)
    if motion_stats is not None and info is not None:
        motion_stats["leaves"]+=1
        motion_stats["retained_vectors"]+=len(motion_predictions)
        motion_stats["peak_vectors"]=max(motion_stats["peak_vectors"],len(motion_predictions))
    dedup=getattr(native,"d01_motion_dedup",None)
    if dedup is not None:
        ac.need(getattr(native,"motion_trials",False) and getattr(native,"d01_leaf_reuse",None) is not None and motion_prune is None and not (tx_select or intra_tx),"motion dedup scope")
        before=len(vectors);vectors=distinct_motion_trials(vectors)
        dedup["leaves"]+=1;dedup["requested"]+=before;dedup["unique"]+=len(vectors);dedup["avoided"]+=before-len(vectors)
    byte_pixels=getattr(native,"d01_byte_pixels",False)
    ac.need(not byte_pixels or not (tx_select or intra_tx),"byte pixel plain partition scope")
    motion_trials=getattr(native,"motion_trials",False)
    ac.need(not motion_trials or (getattr(native,"frontier_enabled",False) and not (tx_select or intra_tx)),"multi-motion plain frontier scope")
    shared=getattr(native,"d01_leaf_reuse",None)
    ac.need(shared is None or (motion_trials and byte_pixels and not (tx_select or intra_tx)),"leaf reuse scope")
    snapshot=leaf_plane_snapshot(t,src,x,y,size,reference is not None) if shared is not None else None
    if shared is not None:
        shared["leaves"]+=1;shared["snapshots"]+=3
        shared["plane_consumers"]+=3*len(vectors)
        shared["avoided_extractions"]+=3*(len(vectors)-1)
    metadata=getattr(native,"d01_leaf_metadata",None)
    ac.need(metadata is None or snapshot is not None,"leaf metadata scope")
    def evaluate(vector,trial_no=0):
        groups=[];preds=[];prepared=[]
        frontier=getattr(native,"frontier_enabled",False)
        for p in range(3):
            n=size if not p else size//2;pw=w if not p else w//2
            px=x*(32 if not p else 16);py=y*(32 if not p else 16)
            if motion_stats is not None and reference is not None and half and any(v%16 for v in vector):
                motion_stats["plane_requests"]+=1
                motion_stats["plane_hits" if vector in motion_predictions else "plane_misses"]+=1
            pred=motion_predictions[vector][p] if vector in motion_predictions else t.prediction(p,px,py,n) if reference is None else (native.predict_partition(reference,t.g,p,x,y,size,vector) if t.visible_height is None else native.predict_partition(reference,t.g,p,x,y,size,vector,t.visible_height)) if half and any(v%16 for v in vector) else reference_prediction(reference,t.g,p,px,py,n,vector,byte_pixels=byte_pixels)
            if metadata is not None:
                preds.append(pred if type(pred) is int else bytes(pred))
                metadata["predictions"]+=1
                metadata["pixel_predictions"]+=int(type(pred) is not int)
            else:preds.append(pred if type(pred) is int else hashlib.sha256(bytes(pred)).hexdigest())
            if snapshot is not None:samples,prof=snapshot[p]
            else:
                samples=(b"".join(src[p][(py+j)*pw+px:(py+j)*pw+px+n] for j in range(n)) if byte_pixels else [v for j in range(n) for v in src[p][(py+j)*pw+px:(py+j)*pw+px+n]])
                prof=t.coeff_profile(p,x,y,size,reference is not None)
            if tx_select==2 and p==0:
                import tx_tree as tree
                prof=tree.profile(t,{},2*x,2*y,n,n)
            if frontier:
                prepared.append(prepare_candidates(native,samples,pred,n,p,x,y,i,ordinal+p,prof,rd_zero or tx_select or intra_tx))
                continue
            groups.append(candidates(native,samples,pred,n,p,x,y,i,ordinal+p,prof,rd_zero or tx_select or intra_tx))
            if tx_select==2 and p==0:
                groups[0].extend(tree.options(t,native,samples,pred,2*x,2*y,size,ordinal,trial=(size,tuple(vector))))
            elif intra_tx and size==64 and p==0:
                import intra_tx as itx
                groups[0].append(itx.candidate(t,native,samples,x,y,ordinal))
            elif tx_select and size==64 and p==0:
                groups[0].append(split_luma(t,native,samples,pred,x,y,ordinal))
        if frontier:
            from candidate_frontier import Request
            ready=tuple(Request(a["index"],a["x"],a["y"],a["p"],a["ordinal"],a["n"],native.qindex,
                                bytes(a["src"]),bytes(a["prediction"]),tuple(tuple(v) for v in a["vectors"]),
                                trial=(size,tuple(vector),trial_no) if motion_trials else (size,tuple(vector)),reference_epoch=i-1 if reference is not None else -1)
                        for a in prepared if a["vectors"])
            # A complete numeric wave must be consumed in original plane
            # order. Dependent luma children still use the original path.
            submit=getattr(native,"submit_score_wave",None)
            if motion_trials:
                numeric=yield ready
            elif submit and ready:
                token=submit(ready)
                pending=iter(ready)
                def consume(a):
                    return native.consume_score_wave(token,next(pending)) if a["vectors"] else []
            else:
                results=native.score_frontier(ready) if ready else ()
                it=iter(results)
                def consume(a):
                    return next(it) if a["vectors"] else []
            if not motion_trials:numeric=[consume(a) for a in prepared]
            for a,values in zip(prepared,numeric):
                groups.append(finish_candidates(native,a,values))
                if a["p"]==0:
                    samples=a["src"];pred=a["prediction"] if reference is not None else a["prediction"][0]
                    if tx_select==2:
                        groups[0].extend(tree.options(t,native,samples,pred,2*x,2*y,size,ordinal,trial=(size,tuple(vector))))
                    elif intra_tx and size==64:
                        import intra_tx as itx
                        groups[0].append(itx.candidate(t,native,samples,x,y,ordinal))
                    elif tx_select and size==64:
                        groups[0].append(split_luma(t,native,samples,pred,x,y,ordinal))
            if not motion_trials:ac.need(next(pending if submit and ready else it,None) is None,"extra frontier result")
        common=None
        if shared is not None:
            common=[]
            if reference is None:
                add(common,"y_mode",0,prior.Y,i,x,y)
                add(common,"uv_mode",0,prior.UV if size==64 else T["uv32"],i,x,y)
            else:common=inter_mode_rows(x,y,i,info,vector,radius,half)
            shared["header_reuses"]+=1
        def headers(skip,split=False):
            rows=[]
            add(rows,"skip",skip,prior.SKIP[sc],i,x,y,sc)
            if common is not None:rows.extend(common)
            elif reference is None:
                add(rows,"y_mode",0,prior.Y,i,x,y)
                add(rows,"uv_mode",0,prior.UV if size==64 else T["uv32"],i,x,y)
            else:rows.extend(inter_mode_rows(x,y,i,info,vector,radius,half))
            if intra_tx:
                import intra_tx as itx
                rows.extend(itx.depth_rows(t,x,y,size,split))
            if tx_select and not skip:
                if tx_select==2:rows.extend(tree.symbols(t,2*x,2*y,size,None)[0])
                else:rows.extend(tx_split_rows(t,x,y,size,split))
            return rows
        h={(skip,split):headers(skip,split) for skip,split in ((0,False),(1,False),(0,True)) if not split or (tx_select or intra_tx) and size==64};hr={k:rate(r) for k,r in h.items()}
        tree_delta=TreeRateDelta(tree.symbols(t,2*x,2*y,size,None)[0]) if tx_select==2 else None
        def score(g):
            skip=int(not any(c["nonzero"] for c in g))
            if intra_tx and skip and "subparts" in g[0]:return (float("inf"),float("inf"),float("inf"),())
            split="subparts" in g[0] and not skip
            bits=hr[skip,split]+(0 if skip else sum(c["bits"] for c in g));sse=sum(c["sse"] for c in g)
            if not skip and "tree_rows" in g[0]:
                bits+=tree_delta(g[0])
            return (sse+native.rd_lambda*bits,bits,sse,tuple(c["key"] for c in g))
        fused_rd=globals().get("d01_rd_choose") if byte_pixels and not (tx_select or intra_tx) else None
        group=fused_rd(groups,hr[0,False],hr[1,False],native.rd_lambda) if fused_rd is not None else min(itertools.product(*groups),key=score)
        skip=int(not any(c["nonzero"] for c in group))
        if skip and ("subparts" in group[0] or "tree_parts" in group[0]):
            group=(next(c for c in groups[0] if not c["nonzero"] and "subparts" not in c and "tree_parts" not in c),)+group[1:]
        header=h[skip,"subparts" in group[0] and not skip]
        if not skip and "tree_rows" in group[0]:header=header[:-1]+group[0]["tree_rows"]
        return score(group),group,skip,header,preds
    def result(g,values=None):
        try:g.send(values)
        except StopIteration as done:return done.value
        raise RuntimeError("unexpected extra motion suspension")
    if motion_trials:
        pending=[evaluate(v,j) for j,v in enumerate(vectors)]
        ready=[next(g) for g in pending]
        combined=tuple(r for wave in ready for r in wave)
        token=native.submit_score_wave(combined) if combined else None
        evaluated=[]
        # Consume every result in original vector/plane order before any
        # selected leaf state is committed.
        for v,g,wave in zip(vectors,pending,ready):
            values={r.plane:native.consume_score_wave(token,r) for r in wave}
            evaluated.append(result(g,[values.get(p,[]) for p in range(3)])+(v,))
        best=min(evaluated,key=lambda r:(r[0],r[-1]))
    else:best=min((result(evaluate(v))+(v,) for v in vectors),key=lambda r:(r[0],r[-1]))
    _,group,skip,header,preds,vector=best
    if metadata is not None:
        metadata["selected_predictions"]+=3
        metadata["selected_hashes"]+=sum(type(p) is bytes for p in preds)
        preds=[p if type(p) is int else hashlib.sha256(p).hexdigest() for p in preds]
    t.rows.extend(header)
    contexts=[]
    for c in group:
        if not skip:t.rows.extend(c["rows"])
        contexts.append((0,0) if skip else c["context"])
    t.commit_leaf(x,y,size,skip,group,contexts,vector,tx_select or intra_tx)
    t.sse+=sum(c["sse"] for c in group)
    t.leaves.append(dict(x=x*32,y=y*32,size=size,skip=skip,skip_context=sc,
        **({"mv":list(vector),"pred_mv":list(info["pred"]),"new_ctx":info["new_ctx"]} if info is not None else {}),
        planes=[dict(plane=p,size=size if not p else size//2,prediction=preds[p],dc_q=c["dc_q"],
            **({"transforms":[dict(x=a*16,y=b*16,size=n,nonzero=[[j,z["coeff"][j]] for j in ac.scan_for(n) if z["coeff"][j]],sse=z["sse"]) for a,b,n,z in c["tree_parts"]]} if "tree_parts" in c else {"transforms":[dict(x=x*32+(k%2)*32,y=y*32+(k//2)*32,size=32,nonzero=[[j,b["coeff"][j]] for j in ac.scan_for(32) if b["coeff"][j]],sse=b["sse"]) for k,b in enumerate(c["subparts"])]} if "subparts" in c else {"nonzero":[[j,c["coeff"][j]] for j in ac.scan_for(size if not p else size//2) if c["coeff"][j]]}),
            sse=c["sse"],sse_dc=c["sse_dc"]) for p,c in enumerate(group)]))

def choose_sb(src,out,cells,g,bx,by,index,native,reference=None,rd_zero=False,search_raw=None,radius=16,half=False,tx_select=False,intra_tx=False,visible_height=None):
    ac.need(native.geometry==g,"partition native geometry")
    x,y=2*bx,2*by;trials=[]
    partial=visible_height is not None and (by+1)*64>visible_height
    # Bottom SB has 56 visible rows: legal NONE, no split/edge TX yet.
    for split in ((False,) if partial else (False,True)):
        t=Trial(out,cells,g,bx,by,index,visible_height);t.partition(x,y,64,3 if split else 0)
        if split:
            for j in range(2):
                for i in range(2):
                    t.partition(x+i,y+j,32,0)
                    leaf(t,src,native,x+i,y+j,32,reference,rd_zero,search_raw,radius,half,tx_select,intra_tx)
        else:leaf(t,src,native,x,y,64,reference,rd_zero,search_raw,radius,half,tx_select,intra_tx)
        bits=rate(t.rows);trials.append(((t.sse+native.rd_lambda*bits,bits,t.sse,int(split)),t))
    return min(trials,key=lambda q:q[0])[1],tuple(k for k,_ in trials)

def skip_grid(cells,geometry):
    w,h=geometry
    return [bool(cells[x,y][1]) for y in range(h//32) for x in range(w//32)]

def tx_grid(cells,geometry):
    w,h=geometry
    return [cells[x//2,y//2][5][(y%2)*2+x%2][0] for y in range(h//16) for x in range(w//16)]

def encode_frame(raw,index,native,geometry,reference=None,rd_zero=False,partition_motion=False,radius=16,half=False,tx_select=False,restoration=None,intra_tx=False,visible_height=None):
    w,h=geometry
    ac.need(geometry in ((192,256),(640,384),(1920,1088)) and len(raw)==w*h*3//2,"aligned adaptive partition geometry")
    ac.need(visible_height is None or (geometry==(1920,1088) and visible_height==1080 and restoration is None),"native edge GLOBALMV partition profile")
    ac.need(reference is None or (type(reference) is bytes and len(reference)==len(raw) and index>0),"inter partition reference")
    ac.need(not partition_motion or reference is not None,"partition motion requires reference")
    ac.need(not half or partition_motion,"partition half-pel requires motion")
    ac.need(not tx_select or reference is not None,"TX select requires inter")
    ac.need(not intra_tx or (reference is None and not tx_select),"intra TX requires key")
    src=(raw[:w*h],raw[w*h:w*h*5//4],raw[w*h*5//4:])
    out=[bytearray(len(p)) for p in src];cells={};rows=[];blocks=[]
    import restoration_wire as rw
    restoration=rw.config(restoration);refs=rw.frame_refs(restoration);pending=[]
    for by in range(h//64):
        for bx in range(w//64):
            t,costs=choose_sb(src,out,cells,geometry,bx,by,index,native,reference,rd_zero,raw if partition_motion else None,radius,half,tx_select,intra_tx,visible_height)
            t.commit()
            if restoration in ("auto","switchable"):pending.append(t.rows)
            elif restoration is not None:
                rw.write_frame_unit(lambda f,v,c:add(rows,f,v,c,index,bx*2,by*2),refs,restoration)
            if restoration not in ("auto","switchable"):rows.extend(t.rows)
            blocks.append(dict(x=bx,y=by,split=len(t.leaves)==4,leaves=t.leaves,costs=[list(c) for c in costs]))
    tile,ledger=(None,{"pending":pending}) if restoration in ("auto","switchable") else ac.entropy(rows,geometry,partition=True,partition_inter=reference is not None,partition_motion=partition_motion,tx_select=tx_select,restoration=restoration,intra_tx=intra_tx)
    return tile,b"".join(out),dict(blocks=blocks,tile=ledger,skip_grid=skip_grid(cells,geometry),**({"tx_splits":[not b["split"] and "transforms" in b["leaves"][0]["planes"][0] for b in blocks]} if tx_select==1 or intra_tx else {"tx_grid":tx_grid(cells,geometry)} if tx_select==2 else {}),partition="adaptive-key-64-32" if reference is None else "adaptive-inter-motion-64-32" if partition_motion else "adaptive-inter-global-64-32",
        **({"reference_sha256":hashlib.sha256(reference).hexdigest()} if reference is not None else {}),
        sse=sum(p["sse"] for b in blocks for leaf in b["leaves"] for p in leaf["planes"]))

def finish_restoration(ledger,choices,geometry,index,inter,partition_motion,tx_select,mode="auto",intra_tx=False):
    import restoration_wire as rw
    w,h=geometry;pending=ledger.pop("pending")
    ac.need(len(choices)==len(pending)==(w//64)*(h//64),"Wiener deferred units")
    refs=rw.frame_refs(mode);rows=[]
    for i,(p,sb) in enumerate(zip(choices,pending)):
        ac.need(p in rw.palette(mode),"restoration portfolio")
        rw.write_selected(lambda f,v,c:add(rows,f,v,c,index,2*(i%(w//64)),2*(i//(w//64))),refs,p,mode)
        rows.extend(sb)
    return ac.entropy(rows,geometry,partition=True,partition_inter=inter,
        partition_motion=partition_motion,tx_select=tx_select,restoration=mode,intra_tx=intra_tx)


def read_coeff(e,p,prof):
    """Developer arithmetic reader; shared normative context/profile, no RDO."""
    size=prof["size"];scan=ac.scan_for(size);v=[0]*min(size,32)**2
    if e.read(prof["skip_cdf"]):return v,(0,0)
    if "tx_type_cdf" in prof:e.expect(prof["tx_type_cdf"],1)
    pt=e.read(prof["eob"])+1
    ac.need(1<=pt<=5,"EOB point")
    if pt<=2:n=pt
    else:
        n=(1<<(pt-2))+1+(e.read(prof["extra"][str(pt-3)])<<(pt-3))
        for shift in range(pt-4,-1,-1):n+=e.bit()<<shift
    ac.need(1<=n<=16,"EOB")
    for i in range(n-1,-1,-1):
        pos=scan[i]
        if i==n-1:m=1+e.read(prof["base_eob"][str(int(i>0))])
        else:m=e.read(prof["base"][str(ac.coeff_base_context(size,pos,v,prof.get("offset")))])
        if m==3:
            ctx=ac.coeff_br_context(pos,v)
            for _ in range(4):
                z=e.read(prof["br"][str(ctx)]);m+=z
                if z<3:break
        v[pos]=m
    cat=total=0
    for i in range(n):
        pos=scan[i];m=v[pos]
        if not m:continue
        if i==0:
            neg=e.read(C["dc_sign"][str(int(p!=0))][str(prof["sign_ctx"])])
            cat=1 if neg else 2
        else:neg=e.bit()
        if m==15:
            k=0
            while not e.bit():
                k+=1;ac.need(k<=9,"Golomb length")
            val=1
            for _ in range(k):val=2*val+e.bit()
            m=14+val
        total+=m;v[pos]=-m if neg else m
    ac.validate_coeff(v,size)
    return v,(min(total,63),cat)

def parse_key(data,index,inverse,geometry,qindex,reference=None,partition_motion=False,radius=16,half=False,tx_select=False,restoration=None,intra_tx=False,visible_height=None):
    from check_wire import Ent
    w,h=geometry;out=[bytearray(w*h),bytearray(w*h//4),bytearray(w*h//4)]
    ac.need(reference is None or (type(reference) is bytes and len(reference)==w*h*3//2 and index>0),"inter partition reference")
    ac.need(visible_height is None or (geometry==(1920,1088) and visible_height==1080 and restoration is None),"native edge GLOBALMV parser profile")
    e=Ent(data);cells={};vectors=[];splits=[];sizes=[];motion=[];tx_splits=[]
    import restoration_wire as rw
    restoration=rw.config(restoration);refs=rw.frame_refs(restoration);units=[]
    def partition(t,x,y,size):
        a=t.cell(x,y-1);l=t.cell(x-1,y)
        ctx=int(a is not None and a[0]<size)+2*int(l is not None and l[0]<size)
        return e.read(T["partition"][str(size)][ctx])
    def read_leaf(t,x,y,size):
        a=t.cell(x,y-1);l=t.cell(x-1,y)
        sc=int(a is not None and a[1])+int(l is not None and l[1])
        skip=e.read(prior.SKIP[sc]);vector=mv.ZERO
        if reference is None:e.expect(prior.Y,0);e.expect(prior.UV if size==64 else T["uv32"],0)
        else:
            if partition_motion:
                info=pm.stack(t.cell,x,y,size,geometry,radius)
                for r,cdf in inter_mode_rows(x,y,index)[:4]:e.expect(cdf,r["symbol"])
                vector=pm.read(e,info,radius,half)
                ac.need(pm.legal(vector,x,y,size,geometry,radius,half) and (vector==mv.ZERO or t.visible_height is None or pm.native_candidate(vector,x,y,size,geometry,radius,t.visible_height,half)),"partition MV domain")
                motion.append(dict(x=x*32,y=y*32,size=size,mv=list(vector),pred_mv=list(info["pred"]),new_ctx=info["new_ctx"]))
            else:
                for r,cdf in inter_mode_rows(x,y,index):e.expect(cdf,r["symbol"])
        tree_leaves=None
        if tx_select==2 and not skip:
            import tx_tree as tree
            tree_leaves=tree.read(e,t,2*x,2*y,size)
        if intra_tx:
            import intra_tx as itx
            tx_split=itx.read_depth(e,t,x,y,size)
        else:tx_split=read_tx_split(e,t,x,y,size) if tx_select==1 and not skip else False
        group=[];contexts=[]
        for p in range(3):
            n=size if not p else size//2
            a,l=t.contexts(p,x,y,size//32)
            if not ((tx_split or tree_leaves is not None) and p==0):
                v,c=([0]*min(n,32)**2,(0,0)) if skip else read_coeff(e,p,t.coeff_profile(p,x,y,size,reference is not None))
            px=x*(32 if not p else 16);py=y*(32 if not p else 16)
            if reference is None:pred=[t.prediction(p,px,py,n)]*(n*n)
            elif half and any(v%16 for v in vector):
                from subpel import partition_scalar
                pred=partition_scalar(reference,geometry,p,x,y,size,vector,t.visible_height)
            else:pred=reference_prediction(reference,geometry,p,px,py,n,vector)
            # Existing native ordinal domain is per SB/plane; the actual
            # partition coordinates are recorded separately in the parser.
            ordinal=index*(w//64)*(h//64)*3+(t.by*(w//64)+t.bx)*3+p
            if tree_leaves is not None and p==0:
                r,vs,ns=tree.decode(e,t,inverse,pred,2*x,2*y,size,ordinal,qindex,tree_leaves)
                group.append(r);contexts.append((0,0));vectors.extend(vs);sizes.extend(ns);continue
            if tx_split and p==0 and intra_tx:
                r,vs=itx.decode(e,t,inverse,x,y,ordinal,qindex,skip)
                group.append(r);contexts.append((0,0));vectors.extend(vs);sizes.extend([32]*len(vs));continue
            if tx_split and p==0:
                local={};parts=[]
                for j in range(2):
                    for i in range(2):
                        a,b=x+i,y+j
                        v,c=read_coeff(e,0,sub_tx_profile(t,a,b,local))
                        r=inverse(dict(size=32,qindex=qindex,ordinal=ordinal,coeff=v,prediction=quadrant(pred,i,j)))
                        ac.need(r["status"]=="OK" and len(r["recon"])==1024,"TX32 inverse")
                        local[a,b]=c;parts.append(r);vectors.append(v);sizes.append(32)
                group.append(dict(recon=combine_subs(parts),subcontexts=list(local.values())))
                contexts.append((0,0));continue
            r=inverse(dict(size=n,qindex=qindex,ordinal=ordinal,coeff=v,prediction=pred))
            ac.need(r["status"]=="OK" and len(r["recon"])==n*n,"partition inverse")
            group.append(r);contexts.append(c);vectors.append(v);sizes.append(n)
        t.commit_leaf(x,y,size,skip,group,contexts,vector,tx_select or intra_tx)
    for by in range(h//64):
        for bx in range(w//64):
            t=Trial(out,cells,geometry,bx,by,index,visible_height);x,y=bx*2,by*2
            if restoration is not None:units.append(rw.read_frame_unit(e,refs,restoration))
            z=partition(t,x,y,64);ac.need(z in (0,3),"partition type")
            ac.need(visible_height is None or (by+1)*64<=visible_height or z==0,"partial SB requires NONE")
            splits.append(z==3)
            if z==3:
                for j in range(2):
                    for i in range(2):
                        ac.need(partition(t,x+i,y+j,32)==0,"partition depth")
                        read_leaf(t,x+i,y+j,32)
            else:read_leaf(t,x,y,64)
            t.commit()
            if tx_select==1 or intra_tx:tx_splits.append(z==0 and t.cell(x,y)[4]==32)
    e.end()
    ac.need(e.count<=(w//64)*(h//64)*((3605 if partition_motion else 3477 if reference is not None else 3457)+(3500 if tx_select==2 else 5*int(tx_select))+rw.symbol_budget(restoration)+4*int(intra_tx)),"partition symbol cap")
    return b"".join(out),vectors,dict(symbols=e.count,partitions=splits,skip_grid=skip_grid(cells,geometry),transform_sizes=sizes,**({"restoration_units":units} if restoration in ("auto","switchable") else {}),**({"tx_splits":tx_splits} if tx_select==1 or intra_tx else {"tx_grid":tx_grid(cells,geometry)} if tx_select==2 else {}),**({"partition_motion":motion} if partition_motion else {}))
