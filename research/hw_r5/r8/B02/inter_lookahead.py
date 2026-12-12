"""Bounded AV1 inter numeric producer and original contextual consumer.

One SB at a time; all mandatory root/split leaves and motion trials. No
precomputed CDF or selected reconstruction. Actual provider callbacks are
called once, then the original codec consumes exact prepared data in order.
"""
from contextlib import ExitStack
from unittest.mock import patch
from collections import deque
from time import perf_counter_ns
from schedule_portfolio import need
from candidate_frontier import Request
from ready_aggregate import groups,pack,split
from group_fill import dispatch_waves

class Lookahead:
    def __init__(self,encoder,native,resident,dispatch,reference_epoch,*,group_fill=False):
        self.ap=encoder.__globals__;self.native=native;self.resident=resident
        self.dispatch=dispatch;self.reference_epoch=reference_epoch
        need(type(group_fill) is bool,'explicit group-fill candidate');self.group_fill=group_fill
        self.orig_choose=self.ap["choose_sb"];self.orig_prepare=self.ap["prepare_candidates"]
        self.orig_search=native.partition_search
        self.orig_submit=native.submit_score_wave;self.orig_consume=native.consume_score_wave
        self.stats=dict(windows=0,leaves=0,logical_waves=0,physical_batches=0,groups=0,candidates=0,
                        prepared=0,prepared_consumed=0,searches=0,refines=0,consumed_waves=0,
                        prepare_ns=0,dispatch_ns=0,pack_ns=0,consume_ns=0,peak_groups=0)
        self.failed=False
    def record_pack(self,ns):self.stats['pack_ns']+=ns
    def choose(self,src,out,cells,g,bx,by,index,native,reference=None,rd_zero=False,search_raw=None,radius=16,half=False,tx_select=False,intra_tx=False,visible_height=None):
        args=(src,out,cells,g,bx,by,index,native,reference,rd_zero,search_raw,radius,half,tx_select,intra_tx,visible_height)
        if reference is None:return self.orig_choose(*args)
        need(not self.failed and native is self.native and rd_zero and search_raw is not None and half and not tx_select and not intra_tx
             and native.motion_trials and native.frontier_enabled and native.d01_byte_pixels and native.d01_leaf_reuse is not None
             and getattr(native,"d01_motion_dedup",None) is None and getattr(native,"motion_search_stats",None) is None
             and getattr(native,"motion_prediction_stats",None) is None,"inter lookahead exact strategy scope")
        import subpel
        pm=self.ap["pm"];zero=self.ap["mv"].ZERO;ac=self.ap["ac"]
        w,h=g;partial=visible_height is not None and (by+1)*64>visible_height
        leaves=[(2*bx,2*by,64)]+([] if partial else [(2*bx+i,2*by+j,32) for j in range(2) for i in range(2)])
        epoch=self.reference_epoch(index);need(type(epoch) is int and 0<=epoch<index,"selected reference epoch")
        search=deque();refines=deque();prepared=deque();waves=[];logical=deque()
        ordinal=index*native.blocks_per_frame+(by*(w//64)+bx)*3
        refine=subpel.refine_partition
        start=perf_counter_ns()
        try:
            for x,y,size in leaves:
                vectors=[zero];preds={}
                if visible_height is None or y*32+size<=visible_height:
                    sa=(search_raw,reference,x,y,size,radius);v,e=self.orig_search(*sa);search.append((sa,(v,e)))
                    if pm.native_candidate(v,x,y,size,g,radius,visible_height):vectors.append(v)
                    ra=(native,search_raw,reference,g,x,y,size,v,radius,visible_height)
                    refined=refine(*ra,predictions=preds)
                    refines.append((ra,refined,dict(preds)))
                    if refined not in vectors and pm.native_candidate(refined,x,y,size,g,radius,visible_height,True):vectors.append(refined)
                wave=[]
                snapshots=[]
                for p,n in enumerate((size,size//2,size//2)):
                    pw=w if p==0 else w//2;px=x*(32 if p==0 else 16);py=y*(32 if p==0 else 16)
                    snapshots.append(b''.join(src[p][(py+j)*pw+px:(py+j)*pw+px+n] for j in range(n)))
                for trial,vector in enumerate(vectors):
                    for p,n in enumerate((size,size//2,size//2)):
                        pw=w if not p else w//2;px=x*(32 if not p else 16);py=y*(32 if not p else 16)
                        samples=snapshots[p]
                        pred=preds[vector][p] if vector in preds else (
                            native.predict_partition(reference,g,p,x,y,size,vector) if visible_height is None else native.predict_partition(reference,g,p,x,y,size,vector,visible_height)
                        ) if any(v%16 for v in vector) else self.ap["reference_prediction"](reference,g,p,px,py,n,vector,byte_pixels=True)
                        pred=bytes(pred)
                        a=self.orig_prepare(native,samples,pred,n,p,x,y,index,ordinal+p,None,True)
                        prepared.append(((samples,pred,n,p,x,y,index,ordinal+p),a))
                        if a["vectors"]:
                            wave.append(Request(index,x,y,p,ordinal+p,n,native.qindex,samples,bytes(a["prediction"]),tuple(tuple(v) for v in a["vectors"]),trial=(size,tuple(vector),trial),reference_epoch=epoch))
                if wave:waves.append(tuple(wave))
            self.stats["prepare_ns"]+=perf_counter_ns()-start
            self.stats["windows"]+=1;self.stats["leaves"]+=len(leaves)
            self.stats["prepared"]+=len(prepared);self.stats["searches"]+=len(search);self.stats["refines"]+=len(refines)
            self.stats["logical_waves"]+=len(waves)
            self.stats["groups"]+=sum(map(len,waves));self.stats["candidates"]+=sum(len(r.vectors) for wave in waves for r in wave)
            start=perf_counter_ns()
            if waves and self.group_fill:
                rows,count,peak=dispatch_waves(tuple(waves),ac.scan_for,ac.validate_coeff,self.resident,self.dispatch,on_pack=self.record_pack)
                logical.extend(rows);self.stats["physical_batches"]+=count
                self.stats["peak_groups"]=max(self.stats["peak_groups"],peak)
            elif waves:
                for chunk in groups(tuple(waves)):
                    pack_start=perf_counter_ns()
                    batch=pack(chunk,ac.scan_for,ac.validate_coeff,self.resident)
                    self.record_pack(perf_counter_ns()-pack_start)
                    values=self.dispatch(batch)
                    for wave,result in zip(chunk,split(batch,values),strict=True):logical.append((wave,result))
                    self.stats["physical_batches"]+=1
                    self.stats["peak_groups"]=max(self.stats["peak_groups"],len(batch.requests))
            self.stats["dispatch_ns"]+=perf_counter_ns()-start
            pending=None;serial=0
            def same_args(a,b):
                # Reference and source object identity, other arguments exact.
                return a[0] is b[0] and a[1] is b[1] and a[2:]==b[2:]
            def get_search(*a):
                need(search,"unexpected search");expected,result=search.popleft();need(same_args(a,expected),"search replay identity");return result
            def get_refine(n,raw,ref,g,x,y,size,seed,radius,visible_height=None,predictions=None,candidate_scores=None):
                need(refines and predictions is not None and candidate_scores is None,"unexpected refine")
                expected,result,preds=refines.popleft()
                need(n is expected[0] and raw is expected[1] and ref is expected[2] and (g,x,y,size,seed,radius,visible_height)==expected[3:],"refine replay identity")
                predictions.update(preds);return result
            def get_prepare(n,s,pr,size,p,x,y,i,o,prof,rd_zero=False):
                need(prepared and n is native and rd_zero is True and prof is not None,"prepare replay scope")
                expected,a=prepared.popleft()
                need((bytes(s),bytes(pr),size,p,x,y,i,o)==expected,"prepare replay identity")
                self.stats["prepared_consumed"]+=1
                return dict(a,src=s,prof=prof,rd_zero=rd_zero)
            def submit(rs):
                nonlocal pending,serial
                need(pending is None and logical,"logical wave credit")
                expected,values=logical.popleft()
                # Original rolling caller uses previous-index placeholder.
                from dataclasses import replace
                need(all(r.reference_epoch==index-1 for r in rs) and (rs==expected if epoch==index-1 else tuple(replace(r,reference_epoch=epoch) for r in rs)==expected),"logical wave identity")
                serial+=1;pending=(serial,rs,values,0);return serial
            def consume(t,r):
                nonlocal pending
                need(pending is not None,"logical wave missing")
                token,rs,values,i=pending;need(t==token and r is rs[i],"logical consume identity")
                result=values[i];i+=1
                if i==len(rs):pending=None;self.stats["consumed_waves"]+=1
                else:pending=(token,rs,values,i)
                return result
            start=perf_counter_ns()
            with ExitStack() as st:
                st.enter_context(patch.dict(self.ap,{"prepare_candidates":get_prepare}))
                st.enter_context(patch.object(native,"partition_search",get_search))
                st.enter_context(patch.object(subpel,"refine_partition",get_refine))
                st.enter_context(patch.object(native,"submit_score_wave",submit))
                st.enter_context(patch.object(native,"consume_score_wave",consume))
                result=self.orig_choose(*args)
            self.stats["consume_ns"]+=perf_counter_ns()-start
            need(not search and not refines and not prepared and not logical and pending is None,"unconsumed numeric work")
            return result
        except BaseException:self.failed=True;raise
    def finish(self):
        s=self.stats
        need(not self.failed and s["prepared"]==s["prepared_consumed"] and s["logical_waves"]==s["consumed_waves"] and s["physical_batches"]<=s["logical_waves"],"lookahead retirement")
        return dict(s,scope="bounded SB numerical lookahead; original contextual RD and commit")
