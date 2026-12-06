"""Bounded inter luma quadtree on a separate 16-pixel context grid.

Prediction/MV cells remain 32-pixel cells. Tree traversal is depth-first,
and the residual contexts are advanced only for the selected candidate.
"""
import adaptive_partition as ap

def points(x,y,n):
    return [(x+i,y+j) for j in range(n//16) for i in range(n//16)]

def children(x,y,n):
    k=n//32
    return [(x+i*k,y+j*k,n//2) for j in range(2) for i in range(2)]

def neighbor(t,local,x,y):
    if (x,y) in local:return local[x,y]
    c=t.cell(x//2,y//2)
    if c is None:return (64,(0,0))
    if len(c)>5:return c[5][(y%2)*2+x%2]
    return (c[0] if c[1] or len(c)==4 else c[4],c[2][0])

def contexts(t,local,x,y,n):
    return ([neighbor(t,local,x+i,y-1)[1] for i in range(n//16)],
            [neighbor(t,local,x-1,y+j)[1] for j in range(n//16)])

def sign_weights(t,y,n):
    if t.visible_height is None:return None
    # Each context cell spans four 4x4 units. The last native1080
    # cell spans only two visible rows, while above spans full width.
    k=n//16
    weights=[4]*k+[min(16,t.visible_height-(y+j)*16)//4 for j in range(k)]
    ap.ac.need(all(w>0 for w in weights),"visible TX tree context")
    return weights

def profile(t,local,x,y,n,root):
    a,l=contexts(t,local,x,y,n)
    weights=sign_weights(t,y,n)
    if n==root:return ap.profile(n,0,a,l,True,weights)
    top=max(v[0] for v in a);left=max(v[0] for v in l)
    ctx=1 if not (top or left) else 2+int(max(top,left)>3) if not (top and left) else 4 if max(top,left)<=3 else 5 if min(top,left)<=3 else 6
    if n==32:return dict(ap.profile(32,0,a,l,True,weights),skip_ctx=ctx,skip_cdf=ap.T["y32_sub_skip"][str(ctx)])
    ap.ac.need(n==16,"TX tree coefficient size")
    sign=sum(w*((v[1]==2)-(v[1]==1)) for v,w in zip(a+l,weights or [1]*len(a+l)))
    T=ap.T
    return dict(size=16,skip_ctx=ctx,skip_cdf=T["y16_sub_skip"][str(ctx)],sign_ctx=1 if sign<0 else 2 if sign>0 else 0,
        eob=T["y16_eob"],extra=T["y16_extra"],base_eob=T["y16_base_eob"],base=T["y16_base"],
        br=T["y16_br"],offset=T["offset16"],tx_type_cdf=T["inter_tx16"])

def split_cdf(t,local,x,y,n,root):
    ctx=(0 if root==64 else 6)+3*int(n!=root)+int(neighbor(t,local,x,y-1)[0]<n)+int(neighbor(t,local,x-1,y)[0]<n)
    return ap.T["tx_split"][ctx],ctx

def mark(local,x,y,n,context=(0,0)):
    local.update({p:(n,context) for p in points(x,y,n)})

def symbols(t,x,y,n,shape):
    """shape is None for unsplit, or a tuple of four child shapes."""
    local={};rows=[];leaves=[]
    def walk(a,b,s,depth,node):
        split=node is not None
        if depth<2:
            cdf,ctx=split_cdf(t,local,a,b,s,n)
            ap.add(rows,"txfm_split",int(split),cdf,t.index,a,b,ctx)
        else:ap.ac.need(not split,"TX depth")
        if split:
            ap.ac.need(s>16 and len(node)==4,"TX tree shape")
            for (u,v,m),child in zip(children(a,b,s),node):walk(u,v,m,depth+1,child)
        else:mark(local,a,b,s);leaves.append((a,b,s))
    walk(x,y,n,0,shape)
    return rows,leaves

def read(e,t,x,y,n):
    local={};leaves=[]
    def walk(a,b,s,depth):
        if depth<2:
            cdf,_=split_cdf(t,local,a,b,s,n)
            split=e.read(cdf)
        else:split=0
        if split:
            ap.ac.need(s>16,"TX tree minimum size")
            for u,v,m in children(a,b,s):walk(u,v,m,depth+1)
        else:mark(local,a,b,s);leaves.append((a,b,s))
    walk(x,y,n,0)
    return leaves

def crop(v,root,x,y,n):
    return [a for j in range(n) for a in v[(y+j)*root+x:(y+j)*root+x+n]]

def merge(parts,root,x,y):
    out=[0]*(root*root)
    for a,b,n,c in parts:
        u=(a-x)*16;v=(b-y)*16
        for j in range(n):out[(v+j)*root+u:(v+j)*root+u+n]=c["recon"][j*n:(j+1)*n]
    return out

def score(c,native):
    return (c["sse"]+native.rd_lambda*c["bits"],c["bits"],c["sse"],c["key"])

def candidate(t,native,samples,pred,x,y,root,ordinal,shape,trial=(),reuse=None):
    # Evaluate bounded tree candidates with actual preceding TX coefficient
    # context, then compare the complete syntax+residual rate.
    rows,leaves=symbols(t,x,y,root,shape)
    local={};parts=[]
    if reuse is not None:
        # Cache lifetime is exactly one options() call: same source, fixed
        # inter prediction, QIndex, ordinal and root. Never cache rows,
        # entropy context, chosen coefficients or RD decisions.
        cache,stats=reuse
        from candidate_frontier import Request
        wave=getattr(native,"child_waves_enabled",False)
        for i in range(0,len(leaves),3 if wave else 1):
            work=[];ready=[]
            for a,b,n in leaves[i:i+(3 if wave else 1)]:
                key=(a,b,n);stats["requests"]+=1
                if key in cache:
                    q,values=cache[key];stats["hits"]+=1;stats["ac_avoided"]+=len(q["vectors"])
                    work.append((key,q,values,None));continue
                src=crop(samples,root,(a-x)*16,(b-y)*16,n)
                pr=crop(pred,root,(a-x)*16,(b-y)*16,n)
                q=ap.prepare_candidates(native,src,pr,n,0,a,b,t.index,ordinal,None,True)
                request=None
                if wave and q["vectors"]:
                    request=Request(t.index,x,y,0,ordinal,n,native.qindex,bytes(src),bytes(pr),
                        tuple(tuple(v) for v in q["vectors"]),trial=(trial,shape),reference_epoch=t.index-1,child=(a-x,b-y,root))
                    ready.append(request)
                work.append((key,q,None,request));stats["misses"]+=1;stats["ac_computed"]+=len(q["vectors"])
            token=native.submit_score_wave(tuple(ready)) if ready else None
            for key,q,values,request in work:
                a,b,n=key
                if values is None:
                    if not q["vectors"]:values=[]
                    elif wave:values=native.consume_score_wave(token,request)
                    else:
                        compact=getattr(native,"score_candidates",None)
                        values=compact(n,q["src"],q["prediction"],q["vectors"],ordinal) if compact else native.candidates([dict(size=n,qindex=native.qindex,ordinal=ordinal,coeff=v,prediction=q["prediction"]) for v in q["vectors"]])
                    cache[key]=(q,values)
                    ap.ac.need(len(cache)<=20,"TX numeric cache cap")
                    stats["peak_entries"]=max(stats["peak_entries"],len(cache))
                # Recompute context-dependent rows and score in original
                # depth-first order, even on a cache hit.
                prepared=dict(q,prof=profile(t,local,a,b,n,root))
                c=min(ap.finish_candidates(native,prepared,values),key=lambda c:score(c,native))
                mark(local,a,b,n,c["context"]);parts.append((a,b,n,c))
    elif getattr(native,"child_waves_enabled",False):
        # Inter prediction is fixed before this tree trial. Numeric work
        # does not read local entropy contexts. Only scoring and marking
        # are causal. Limit each wave to three disjoint child groups.
        from candidate_frontier import Request
        ap.ac.need(type(pred) is not int and t.index>0 and bool(trial),"child wave requires fixed inter prediction")
        for i in range(0,len(leaves),3):
            prepared=[];ready=[]
            for a,b,n in leaves[i:i+3]:
                src=crop(samples,root,(a-x)*16,(b-y)*16,n)
                pr=crop(pred,root,(a-x)*16,(b-y)*16,n)
                q=ap.prepare_candidates(native,src,pr,n,0,a,b,t.index,ordinal,None,True)
                prepared.append(q)
                if q["vectors"]:
                    ready.append(Request(t.index,x,y,0,ordinal,n,native.qindex,bytes(src),bytes(pr),
                        tuple(tuple(v) for v in q["vectors"]),trial=(trial,shape),reference_epoch=t.index-1,
                        child=(a-x,b-y,root)))
            ready=tuple(ready)
            token=native.submit_score_wave(ready) if ready else None
            it=iter(ready)
            for q in prepared:
                a,b,n=q["x"],q["y"],q["n"]
                q["prof"]=profile(t,local,a,b,n,root)
                cs=ap.finish_candidates(native,q,native.consume_score_wave(token,next(it)) if q["vectors"] else [])
                c=min(cs,key=lambda c:score(c,native))
                mark(local,a,b,n,c["context"]);parts.append((a,b,n,c))
            ap.ac.need(next(it,None) is None,"extra child result")
    else:
        for a,b,n in leaves:
            prof=profile(t,local,a,b,n,root)
            src=crop(samples,root,(a-x)*16,(b-y)*16,n)
            pr=crop(pred,root,(a-x)*16,(b-y)*16,n)
            cs=ap.candidates(native,src,pr,n,0,a,b,t.index,ordinal,prof,True)
            c=min(cs,key=lambda c:score(c,native))
            mark(local,a,b,n,c["context"]);parts.append((a,b,n,c))
    return dict(recon=merge(parts,root,x,y),sse=sum(c["sse"] for _,_,_,c in parts),
        bits=sum(c["bits"] for _,_,_,c in parts),rows=[r for _,_,_,c in parts for r in c["rows"]],
        tree_rows=rows,grid=local,context=(0,0),nonzero=any(c["nonzero"] for _,_,_,c in parts),
        key=tuple(v for _,_,_,c in parts for v in c["key"]),dc_q=0,
        sse_dc=sum(c["sse_dc"] for _,_,_,c in parts),tree_parts=parts)

def refinement_shapes(coarse):
    """Experimental lossy search: refine high-error TX32 quadrants.

    Threshold is 64 squared luma levels per pixel; not a proven RD bound.
    Always keep coarse; at most one additional shape. Stable raster ties.
    """
    split=(None,)*4
    parts=coarse["tree_parts"]
    ap.ac.need(len(parts)==4 and all(n==32 for _,_,n,_ in parts),"coarse TX32 partition")
    errors=[c["sse"] for _,_,_,c in parts]
    hot=[i for i,s in enumerate(errors) if s>=64*32*32]
    if len(hot)>=3:return [(split,)*4]
    if not hot:return []
    k=max(hot,key=lambda i:errors[i])
    return [tuple(split if i==k else None for i in range(4))]

def options(t,native,samples,pred,x,y,root,ordinal,trial=()):
    # Four TX32, all TX16, plus four one-quadrant refinements. A bounded
    # portfolio (not exhaustive 16 masks) keeps normal encode cost down.
    split=(None,)*4
    shapes=[split] if root==32 else [split,(split,)*4]+[tuple(split if i==k else None for i in range(4)) for k in range(4)]
    stats=getattr(native,"tx_numeric_reuse",None)
    reuse=None
    if stats is not None:
        ap.ac.need(type(pred) is not int and t.index>0,"TX numeric reuse fixed inter only")
        stats["portfolios"]+=1
        reuse=({},stats)
    prune=getattr(native,"tx_prune_stats",None)
    if prune is None:return [candidate(t,native,samples,pred,x,y,root,ordinal,s,trial,reuse) for s in shapes]
    prune["portfolios"]+=1;prune["full_shapes"]+=len(shapes)
    coarse=candidate(t,native,samples,pred,x,y,root,ordinal,shapes[0],trial,reuse)
    rest=refinement_shapes(coarse) if root==64 else []
    prune["evaluated_shapes"]+=1+len(rest)
    if root==64:prune["root64"]+=1;prune["refined64"]+=bool(rest)
    return [coarse]+[candidate(t,native,samples,pred,x,y,root,ordinal,s,trial,reuse) for s in rest]

def decode(e,t,inverse,pred,x,y,root,ordinal,qindex,leaves):
    local={};parts=[];vectors=[];sizes=[]
    for a,b,n in leaves:
        v,c=ap.read_coeff(e,0,profile(t,local,a,b,n,root))
        r=inverse(dict(size=n,qindex=qindex,ordinal=ordinal,coeff=v,prediction=crop(pred,root,(a-x)*16,(b-y)*16,n)))
        ap.ac.need(r["status"]=="OK" and len(r["recon"])==n*n,"TX tree inverse")
        mark(local,a,b,n,c);parts.append((a,b,n,r));vectors.append(v);sizes.append(n)
    return dict(recon=merge(parts,root,x,y),grid=local),vectors,sizes
