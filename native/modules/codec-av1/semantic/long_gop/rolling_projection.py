"""C02 actual B05 candidate/RD graph on each selected committed rolling reference.
Fixed Q208 provider; no implicit fallback to CPU for device failure.
"""
import copy
from unittest.mock import patch
from regional_mode import rank,need,ZERO
from projection_portfolio import Portfolio
from frame_handoff import handoff

def encode_inter(source,ref,native,batch,graph,bridge,*,cubin=None,resident=None,handoff_lib=None,rewritten=False,inject=False,restoration=8):
    import adaptive_partition as ap,partition_mv as pm,subpel,ac_wire as ac
    w,h=640,384;g=(w,h);q=208;k=4
    need(native.qindex==q and len(source)==len(ref)==368640,"fixed B05 physical profile")
    handoff_stats=None
    if resident:
        need(cubin and handoff_lib and graph,"explicit physical route")
        source,ref,handoff_stats=handoff(handoff_lib,source,ref)
    original_leaf=ap.leaf
    counts=dict(regions=0,pool=0,evaluated=0,nonzero_trials=0)
    def staged(t,src,nat,x,y,size,reference=None,rd_zero=False,search_raw=None,radius=16,half=False,tx_select=False,intra_tx=False):
        need(nat is native and reference is ref and search_raw==source and rd_zero and half and not tx_select and not intra_tx and radius==16,"actual inter readiness/profile")
        seed,_=nat.partition_search(source,ref,x,y,size,16)
        refined=subpel.refine_partition(nat,source,ref,g,x,y,size,seed,16)
        candidates=tuple(dict.fromkeys([ZERO]+[v for v in (seed,refined) if pm.native_candidate(v,x,y,size,g,16,None,True)]))
        def pack(v):
            sources=[];predictions=[]
            for p in range(3):
                scale=1 if p==0 else 2;n=size//scale;pw=w//scale
                px=x*32//scale;py=y*32//scale
                s=b"".join(src[p][(py+j)*pw+px:(py+j)*pw+px+n] for j in range(n))
                pred=nat.predict_partition(ref,g,p,x,y,size,v) if any(z%16 for z in v) else ap.reference_prediction(ref,g,p,px,py,n,v)
                sources.append(s);predictions.append(bytes(pred))
            return b"".join(sources),b"".join(predictions)
        packed=[pack(v) for v in candidates]
        source_block=packed[0][0];need(all(a==source_block for a,b in packed),"source identity")
        def cheap(v):
            a,b=packed[candidates.index(v)];off=0;total=0
            for n in (size,size//2,size//2):
                total+=sum(abs(a[off+j*n+i]-b[off+j*n+i]) for j in range(0,n,4) for i in range(0,n,4));off+=n*n
            return total
        shortlist,scores=batch.rank(size,source_block,[b for a,b in packed],candidates,k)
        need((shortlist,scores)==rank(candidates,cheap,k,reference_ready=True),"native scalar parity")
        counts["regions"]+=1;counts["pool"]+=len(candidates);counts["evaluated"]+=len(shortlist)
        selected_blocks=[packed[candidates.index(v)] for v in shortlist]
        portfolio.vectors=shortlist
        trials=[]
        def select():
            for v in shortlist:
                trial=copy.copy(t);trial.local=dict(t.local);trial.rows=list(t.rows);trial.leaves=list(t.leaves)
                trial.planes=[bytearray(p) for p in t.planes]
                need(trial.cells is t.cells and trial.out is t.out,"committed context identity")
                before=len(trial.rows);sse0=trial.sse
                def search(raw_arg,ref_arg,rx,ry,sz,r):
                    need(raw_arg==source and ref_arg is ref and (rx,ry,sz,r)==(x,y,size,16),"search identity")
                    return (v if all(z%16==0 for z in v) else ZERO),0
                def refine(n,raw_arg,ref_arg,geometry,rx,ry,sz,seed,r,*args):
                    need(n is nat and raw_arg==source and ref_arg is ref and geometry==g and (rx,ry,sz,r)==(x,y,size,16),"refine identity")
                    return v
                with patch.object(nat,"partition_search",search),patch.object(subpel,"refine_partition",refine):
                    original_leaf(trial,src,nat,x,y,size,reference,rd_zero,search_raw,radius,half,tx_select,intra_tx)
                bits=ap.rate(trial.rows[before:]);sse=trial.sse-sse0
                chosen=tuple(trial.leaves[-1]["mv"])
                need(chosen in (ZERO,v),"selected outside trial")
                counts["nonzero_trials"]+=int(chosen!=ZERO)
                trials.append(((sse+nat.rd_lambda*bits,bits,sse,chosen,v),trial))
            return min(range(len(trials)),key=lambda j:trials[j][0])
        def commit(j):
            best=trials[j][1]
            t.local,t.rows,t.leaves,t.planes,t.sse=best.local,best.rows,best.leaves,best.planes,best.sse
        if graph:
            stats=graph.execute(portfolio,x,y,size,selected_blocks,select,commit,rewritten=rewritten,inject=inject)
            for name,value in stats.items():
                if name=="resident_bytes":counts["graph_peak_resident_bytes"]=max(counts.get("graph_peak_resident_bytes",0),value)
                else:counts["graph_"+name]=counts.get("graph_"+name,0)+value
        else:
            portfolio.prepare(x,y,size,selected_blocks)
            commit(select())

    with Portfolio(bridge,cubin,q,ap,ac,resident=resident,source=source,reference=ref) as portfolio:
        with patch.object(ap,"leaf",staged),patch.object(ap,"candidates",portfolio.augment):
            tile,y,ledger=ap.encode_frame(source,1,native,g,reference=ref,rd_zero=True,partition_motion=True,half=True,restoration=restoration)
        counts.update(portfolio.stats);counts.update(portfolio.selected(ledger,y,ref,native,g))
    need(counts["regions"]==300 and counts["evaluated"]<=4*counts["regions"],"bounded selected reference work")
    return tile,y,ledger,dict(**counts,projection_sha256=portfolio.digest.hexdigest(),device=portfolio.device_stats,handoff=handoff_stats)
