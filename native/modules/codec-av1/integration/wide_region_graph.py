"""1080p inter-region adapter for the inherited B05 graph and B04 bridge.

Host-mediated projection, optional existing compact CUDA residual scorer.
The bottom padded SB is NONE/zero-motion only. No resident or filter claim.
"""
import copy
from pathlib import Path
from threading import get_ident
from unittest.mock import patch
from schedule_portfolio import need, identity
from stream_output import digest_file
from wide_reference import INTERNAL, VISIBLE, FRAME

ZERO=(0,0)
WIDTH,HEIGHT=INTERNAL
VISIBLE_HEIGHT=VISIBLE[1]
REGIONS=(WIDTH//64)*(5*(VISIBLE_HEIGHT//64)+1)


def geometry(x,y,size):
    need(type(x) is int and type(y) is int and size in (32,64) and x>=0 and y>=0 and
         x*32+size<=WIDTH and y*32+size<=HEIGHT,'wide region extent')
    need(size!=64 or (x%2==y%2==0),'wide root alignment')
    partial=y*32+size>VISIBLE_HEIGHT
    need(size==64 or y*32<(VISIBLE_HEIGHT//64)*64,'wide partial NONE only')
    return partial


def vectors_for(native,pm,subpel,source,reference,x,y,size):
    if geometry(x,y,size):return (ZERO,)
    seed,_=native.partition_search(source,reference,x,y,size,16)
    refined=subpel.refine_partition(native,source,reference,INTERNAL,x,y,size,seed,16,VISIBLE_HEIGHT)
    return tuple(dict.fromkeys([ZERO]+[v for v in (seed,refined) if pm.native_candidate(v,x,y,size,INTERNAL,16,VISIBLE_HEIGHT,True)]))


def prediction(native,ap,reference,p,x,y,size,v):
    scale=1 if p==0 else 2;n=size//scale;px=x*32//scale;py=y*32//scale
    return bytes(native.predict_partition(reference,INTERNAL,p,x,y,size,v,VISIBLE_HEIGHT) if any(z%16 for z in v)
                 else ap.reference_prediction(reference,INTERNAL,p,px,py,n,v))


def packed_block(native,ap,src,reference,x,y,size,v):
    sources=[];predictions=[]
    for p in range(3):
        scale=1 if p==0 else 2;n=size//scale;pw=WIDTH//scale;px=x*32//scale;py=y*32//scale
        sources.append(b''.join(src[p][(py+j)*pw+px:(py+j)*pw+px+n] for j in range(n)))
        predictions.append(prediction(native,ap,reference,p,x,y,size,v))
    a,b=b''.join(sources),b''.join(predictions)
    need(len(a)==len(b)==size*size*3//2,'wide packed block')
    return a,b


def portfolio_type(base,key):
    """Only index/edge adaptation; inherit projection prepare/ABI and close."""
    class WidePortfolio(base):
        def __init__(self,*args,index,**kwargs):
            need(type(index) is int and 1<=index<=3,'wide portfolio picture')
            need(not kwargs.get('resident'),'wide resident provider not admitted')
            self.index=index
            super().__init__(*args,**kwargs)
            need(not self.resident,'wide resident provider not admitted')

        def augment(self,native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero=False):
            s,pr=bytes(src),bytes(pred);k=key(p,x,y,n,pr)
            need(index==self.index and rd_zero is True and k in self.current,'wide unprepared or stale region')
            a,b,result=self.current[k];need(a==s and b==pr,'wide exact source/prediction')
            self.stats['consumed']+=1
            choices=self.orig(native,src,pred,n,p,x,y,index,ordinal,prof,rd_zero)
            if result is None:return choices
            v,rec,sse=result;anchor=choices[0]
            if any(c['coeff']==v for c in choices):self.stats['duplicates']+=1;return choices
            if sse>anchor['sse_dc']:self.stats['sse_rejects']+=1;return choices
            rows,ctx=self.ap.tx_rows(v,p,x,y,index,prof);scan=self.ac.scan_for(n)
            c=dict(coeff=v,recon=list(rec),sse=sse,bits=self.ap.rate(rows),rows=rows,context=ctx,nonzero=any(v),key=tuple(v[pos] for pos in sorted(scan)),dc_q=anchor['dc_q'],sse_dc=anchor['sse_dc'])
            if k in self.added:need(self.added[k]==result,'wide candidate drift')
            self.added[k]=result;self.stats['added']+=1
            return choices+[c]

        def selected(self,ledger,recon,reference,native,g):
            need(g==INTERNAL,'wide selected geometry');count=0;nonzero=0
            for block in ledger['blocks']:
                for leaf in block['leaves']:
                    x,y,size=leaf['x']//32,leaf['y']//32,leaf['size'];mv=tuple(leaf['mv'])
                    need(not geometry(x,y,size) or mv==ZERO,'wide partial motion')
                    for p in leaf['planes']:
                        plane,n=p['plane'],p['size'];scale=32 if plane==0 else 16
                        pred=prediction(native,self.ap,reference,plane,x,y,size,mv);k=key(plane,x,y,n,pred)
                        if k not in self.added:continue
                        v,rec,sse=self.added[k]
                        if p['nonzero']!=[[j,v[j]] for j in self.ac.scan_for(n) if v[j]]:continue
                        got=bytes(self.ap.reference_prediction(recon,g,plane,x*scale,y*scale,n))
                        need(got==rec and p['sse']==sse,'wide selected reconstruction')
                        count+=1;nonzero+=int(any(mv))
            return dict(selected=count,selected_nonzero_motion=nonzero)
    return WidePortfolio


def encode_inter(source,reference,index,native,*,ap,pm,subpel,ac,batch,graph,bridge,portfolio_factory,rank,rewritten=False,resident=None,resident_cubin=None):
    need(type(source) is type(reference) is bytes and len(source)==len(reference)==FRAME and
         native.geometry==INTERNAL and native.qindex==208 and 1<=index<=3,'wide inter profile')
    need(not getattr(native,'frontier_enabled',False),'wide graph uses compact residual provider')
    original_leaf=ap.leaf;counts=dict(regions=0,partial_regions=0,pool=0,evaluated=0,nonzero_trials=0)
    def staged(t,src,nat,x,y,size,reference=None,rd_zero=False,search_raw=None,radius=16,half=False,tx_select=False,intra_tx=False):
        need(nat is native and reference is ref and search_raw==source and t.index==index and t.visible_height==VISIBLE_HEIGHT and
             rd_zero and half and not tx_select and not intra_tx and radius==16,'wide leaf profile')
        partial=geometry(x,y,size);candidates=vectors_for(nat,pm,subpel,source,ref,x,y,size)
        packed=[packed_block(nat,ap,src,ref,x,y,size,v) for v in candidates]
        source_block=packed[0][0];need(all(a==source_block for a,b in packed),'wide source identity')
        def cheap(v):
            a,b=packed[candidates.index(v)];off=0;total=0
            for n in (size,size//2,size//2):
                total+=sum(abs(a[off+j*n+i]-b[off+j*n+i]) for j in range(0,n,4) for i in range(0,n,4));off+=n*n
            return total
        shortlist,scores=batch.rank(size,source_block,[b for a,b in packed],candidates,4)
        need((shortlist,scores)==rank(candidates,cheap,4,reference_ready=True),'wide rank parity')
        counts['regions']+=1;counts['partial_regions']+=int(partial);counts['pool']+=len(candidates);counts['evaluated']+=len(shortlist)
        portfolio.vectors=shortlist;trials=[]
        def select():
            for v in shortlist:
                trial=copy.copy(t);trial.local=dict(t.local);trial.rows=list(t.rows);trial.leaves=list(t.leaves);trial.planes=[bytearray(p) for p in t.planes]
                need(trial.cells is t.cells and trial.out is t.out,'wide causal context')
                before=len(trial.rows);sse0=trial.sse
                def search(raw_arg,ref_arg,rx,ry,sz,r):
                    need(not partial and raw_arg==source and ref_arg is ref and (rx,ry,sz,r)==(x,y,size,16),'wide search binding')
                    return (v if all(z%16==0 for z in v) else ZERO),0
                def refine(n,raw_arg,ref_arg,g,rx,ry,sz,seed,r,visible_height=None,*args):
                    need(not partial and n is nat and raw_arg==source and ref_arg is ref and g==INTERNAL and (rx,ry,sz,r,visible_height)==(x,y,size,16,VISIBLE_HEIGHT),'wide refine binding')
                    return v
                with patch.object(nat,'partition_search',search),patch.object(subpel,'refine_partition',refine):
                    original_leaf(trial,src,nat,x,y,size,ref,rd_zero,search_raw,radius,half,tx_select,intra_tx)
                bits=ap.rate(trial.rows[before:]);sse=trial.sse-sse0;chosen=tuple(trial.leaves[-1]['mv'])
                need(chosen in (ZERO,v),'wide selected outside trial');counts['nonzero_trials']+=int(chosen!=ZERO)
                trials.append(((sse+nat.rd_lambda*bits,bits,sse,chosen,v),trial))
            return min(range(len(trials)),key=lambda j:trials[j][0])
        def commit(j):
            best=trials[j][1];t.local,t.rows,t.leaves,t.planes,t.sse=best.local,best.rows,best.leaves,best.planes,best.sse
        stats=graph.execute(portfolio,x,y,size,[packed[candidates.index(v)] for v in shortlist],select,commit,rewritten=rewritten)
        for name,value in stats.items():
            if name=='resident_bytes':counts['graph_peak_resident_bytes']=max(counts.get('graph_peak_resident_bytes',0),value)
            else:counts['graph_'+name]=counts.get('graph_'+name,0)+value
    ref=reference
    options={} if resident is None else dict(resident=resident,source=source,reference=ref)
    with portfolio_factory(bridge,resident_cubin,208,ap,ac,index=index,**options) as portfolio:
        with patch.object(ap,'leaf',staged),patch.object(ap,'candidates',portfolio.augment):
            tile,y,ledger=ap.encode_frame(source,index,native,INTERNAL,reference=ref,rd_zero=True,partition_motion=True,half=True,visible_height=VISIBLE_HEIGHT)
        counts.update(portfolio.stats);counts.update(portfolio.selected(ledger,y,ref,native,INTERNAL))
    need(counts['regions']==REGIONS and counts['partial_regions']==WIDTH//64 and counts['regions']<=counts['evaluated']<=3*counts['regions'],'wide region accounting')
    need(all(counts['graph_'+k]==v*REGIONS for k,v in (('computes',2),('commits',1),('proofs',3),('retired',3),('certificates',1))),'wide graph terminal proof')
    need((portfolio.device_stats is not None)==(resident is not None),'wide projection route proof')
    if resident is not None:verify_resident_frame(portfolio.device_stats,counts)
    return tile,y,ledger,dict(counts,projection_sha256=portfolio.digest.hexdigest(),projection_device=portfolio.device_stats)


class WideGraph:
    """Frame callback used by the existing rolling GOP owner. Explicit pins."""
    def __init__(self,pins,*,rewritten=False):
        base={'rank','graph','bridge','entropy'}
        need(type(pins) is dict and set(pins) in (base,base|{'resident','resident_cubin'}) and type(rewritten) is bool,'wide graph pins')
        self.paths={};self.pins=copy.deepcopy(pins);self.rewritten=rewritten;self.owner=get_ident();self.failed=False
        for k,v in pins.items():
            need(type(v) is dict and set(v)=={'path','sha256'} and identity(v['sha256'],64),'wide graph asset pin')
            p=Path(v['path']);need(p.is_absolute() and p.resolve()==p,'wide graph asset path');self.paths[k]=p
        self.check_identity()
        import adaptive_partition as ap,partition_mv as pm,subpel,ac_wire as ac
        from native_rank import NativeRank
        from region_graph import RegionGraph
        from projection_portfolio import Portfolio,key
        from selected_rate import Entropy
        from regional_mode import rank
        self.ap=ap;self.pm=pm;self.subpel=subpel;self.ac=ac;self.rank=rank
        self.batch=NativeRank(self.paths['rank']);self.graph=RegionGraph(self.paths['graph']);self.portfolio=portfolio_type(Portfolio,key);self.entropy=Entropy(self.paths['entropy'],ac);self.window=None
        if 'resident' in self.paths:
            from wide_resident import WideResidentWindow
            self.window=WideResidentWindow(self.paths['resident'],self.paths['resident_cubin'])
            self.portfolio=self.window.portfolio_factory(self.portfolio)
    def check_identity(self):
        need(all(digest_file(p)==self.pins[k]['sha256'] for k,p in self.paths.items()),'wide graph asset drift')
    def encode(self,raw,index,native,g,**kw):
        need(get_ident()==self.owner and not self.failed and g==INTERNAL and kw.get('visible_height')==VISIBLE_HEIGHT,'wide graph owner/profile')
        try:
            if kw.get('reference') is None:
                if self.window:self.window.flush()
                (tile,y,ledger),entropy=self.entropy.encode(lambda:self.ap.encode_frame(raw,index,native,g,**kw));proof=None
            else:
                need(set(kw)=={'reference','rd_zero','partition_motion','radius','half','visible_height'} and kw['rd_zero'] and kw['partition_motion'] and kw['half'] and kw['radius']==16,'wide graph inter scope')
                (tile,y,ledger,proof),entropy=self.entropy.encode(lambda:encode_inter(raw,kw['reference'],index,native,ap=self.ap,pm=self.pm,subpel=self.subpel,ac=self.ac,batch=self.batch,graph=self.graph,bridge=self.paths['bridge'],portfolio_factory=self.portfolio,rank=self.rank,rewritten=self.rewritten,resident=self.paths.get('resident'),resident_cubin=self.paths.get('resident_cubin')))
            ledger['wide_graph']=dict(projection=proof,entropy=entropy,scope='B05 regional graph; resident projection' if self.window else 'host-mediated B05 regional graph; no resident/filter claim')
            self.check_identity();return tile,y,ledger
        except BaseException:
            self.failed=True;self.abort();raise

    def finish(self):
        self.check_identity()
        return self.window.finish() if self.window else None

    def abort(self):
        if self.window:self.window.abort()


def verify_resident_frame(d,p):
    need(d['frame_complete']==1 and d['reference_reused'] in (0,1) and d['waves']==d['proofs']==REGIONS and d['items']==p['ready'] and d['launches']==3*REGIONS and d['h2d']==(2-d['reference_reused'])*FRAME+40*d['items'] and d['d2h']>0,'wide resident frame proof')

def verify_graph_frames(rows):
    """Recheck graph/entropy scope before publication and on receipt readback."""
    need(type(rows) is list and 2<=len(rows)<=4,'wide graph frame extent')
    inter=regions=0
    for i,row in enumerate(rows):
        need(row['index']==i and type(row['key']) is bool,'wide graph frame identity')
        proof=row['wide_graph'];e=proof['entropy'];p=proof['projection']
        need(type(e['symbols']) is int and e['symbols']>0 and type(e['payload_bytes']) is int and e['payload_bytes']>0 and identity(e['payload_sha256'],64),'wide native entropy receipt')
        if row['key']:
            need(p is None,'unexpected key inter graph');continue
        inter+=1;regions+=REGIONS
        need(p['regions']==p['waves']==REGIONS and p['partial_regions']==WIDTH//64 and REGIONS<=p['evaluated']<=p['pool']<=3*REGIONS,'wide graph work receipt')
        need(all(p['graph_'+k]==v*REGIONS for k,v in (('computes',2),('commits',1),('proofs',3),('retired',3),('certificates',1))),'wide graph completion receipt')
        need(identity(p['projection_sha256'],64),'wide projection receipt')
        if p['projection_device'] is not None:verify_resident_frame(p['projection_device'],p)
    return dict(inter_frames=inter,regions=regions,scope='native entropy plus inter regional graph; no filter claim')
