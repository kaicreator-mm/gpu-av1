"""D01 semantic work and physical placement evidence, independent of timings.
Logical work is invariant across eligible providers. Physical work is checked
against its own receipts, not forced to match an unoptimized provider.
"""
from schedule_portfolio import identity, need

COUNTS=('regions','pool','evaluated','nonzero_trials','waves','ready','rejects',
        'duplicates','sse_rejects','added','consumed','selected','selected_nonzero_motion',
        'graph_computes','graph_commits','graph_proofs','graph_retired','graph_certificates',
        'graph_executed_rewrite','graph_optimizer_selected_rewrite')


def counts(obj,names):
    r={k:obj[k] for k in names}
    need(all(type(x) is int and x>=0 for x in r.values()),'work counter domain')
    return r


class GraphEvidence:
    def __init__(self,knobs):
        self.k=knobs;self.regions=self.logical=self.inter=self.score_ac=0
        self.h2d=self.d2h=self.ref_reuses=self.windows=0;self.window_frames=0
        self.last_reference=None;self.filter_frames=0;self.filter_open=0

    def picture(self,row):
        k=self.k;e=row['evidence'];p=e['graph_proof'];key=row['key']
        need(p is not None,'missing graph proof')
        entropy=p['entropy'];ec=counts(entropy,('symbols','payload_bytes'))
        need(ec['symbols']>0 and ec['payload_bytes']>0 and identity(entropy['payload_sha256'],64),'entropy evidence')
        filters=p['filters'];need(type(filters) is list and len(filters)==3,'filter chain extent')
        for i,(stage,f) in enumerate(zip(('deblock','cdef','restoration'),filters)):
            need(f['stage']==stage and all(identity(f[x],64) for x in ('input_sha256','output_sha256')) and
                 (i==0 or f['input_sha256']==filters[i-1]['output_sha256']),'filter chain identity')
        need(filters[-1]['output_sha256']==row['recon_sha256'],'filter reconstruction identity')
        # Every GPU scoring candidate must have actual per-picture numeric work.
        score=p.get('rd_score_device');f=p.get('filter_device')
        if k.route=='graph-sm70' and k.filter_window==1:
            need(f is not None and f['context_destroyed'] is True and not f['cleanup_errors'] and
                 f['loop_filters']['calls']==dict(deblock=1,cdef=1,restoration=1) and not f['loop_filters']['publication_pending'],'filter device evidence')
            if k.gpu_rd_score and not key:
                need(score is not None,'GPU RD score evidence missing')
                c=counts(score,('calls','dc_cpu','ac_gpu','batches','h2d','d2h'))
                sizes=score['by_size'];need(set(sizes)=={'16','32','64'} and all(type(v) is int and v>=0 for v in sizes.values()),'GPU RD size evidence')
                need(c['calls']>=c['batches']>0 and c['batches']<=c['ac_gpu']<=2*c['batches'] and sum(sizes.values())==c['ac_gpu'] and
                     c['d2h']==sum(int(n)**2*v+12*v for n,v in sizes.items()) and
                     f['ac']==f['compact_ac']==c['ac_gpu'] and f['batches']==f['compact_batches']==c['batches'] and f['by_size']==sizes and
                     f['upload_bytes']-f['loop_filters']['upload_bytes']==c['h2d'] and f['download_bytes']-f['loop_filters']['download_bytes']==c['d2h'],'GPU RD score accounting')
                self.score_ac+=c['ac_gpu']
            else:need(score is None and f['ac']==0,'unexpected GPU RD score')
        else:
            need(score is None and f is None,'unexpected filter or score device')
            fw=p.get('filter_window')
            if k.route=='graph-sm70':
                need(fw is not None and fw['window_start']==row['index']-self.filter_open and fw['window_index']==self.filter_open,'filter window identity')
                self.filter_open+=1;self.filter_frames+=1
                terminal=fw['terminal']
                if terminal is None:need(self.filter_open<k.filter_window,'filter window terminal absent')
                else:
                    m=terminal['loop_filters'];n=self.filter_open
                    need(terminal['context_destroyed'] is True and not terminal['cleanup_errors'] and terminal['ac']==0 and
                         m['calls']==dict(deblock=n,cdef=n,restoration=n) and m['chain_frames']==n and not m['chain_active'] and not m['publication_pending'],'filter window terminal evidence')
                    self.filter_open=0
            else:need(fw is None,'unexpected filter window')
        projection=p['projection'];work=None
        if key:
            need(projection is None,'key projection');self.window_frames=0;self.last_reference=None
        else:
            c=counts(projection,COUNTS)
            need(c['regions']==c['waves']==c['graph_certificates']==300 and 300<=c['evaluated']<=1200 and c['evaluated']<=c['pool'] and
                 (c['graph_computes'],c['graph_commits'],c['graph_proofs'],c['graph_retired'])==(600,300,900,900) and
                 c['consumed']>0 and c['selected_nonzero_motion']<=c['selected'] and identity(projection['projection_sha256'],64),'graph work extent')
            work=dict(c,projection_sha256=projection['projection_sha256'])
            self.regions+=c['regions'];self.logical+=c['consumed'];self.inter+=1
            d,h=projection['device'],projection['handoff']
            if k.route=='graph-cpu':need(d is None and h is None,'unexpected projection device')
            else:
                need(d is not None and h is not None,'projection device evidence')
                n=counts(d,('waves','items','h2d','d2h','launches','proofs'))
                need(n['waves']==n['proofs']==300 and n['items']==c['ready'] and n['launches']==900,'projection physical work')
                reused=0
                if k.resident_window==1:need(d['closed']==1,'projection close evidence')
                else:
                    ref=e['reference_sha256'];need(identity(ref,64),'resident reference identity')
                    reused=int(self.window_frames>0 and self.last_reference==ref)
                    if self.window_frames==0:self.windows+=1
                    self.window_frames+=1
                    need(d['frame_complete']==1 and d['window_frames']==self.window_frames and d['reference_reused']==reused,'resident frame evidence')
                    self.last_reference=ref
                    if self.window_frames==k.resident_window:self.window_frames=0;self.last_reference=None
                need(n['h2d']==(2-reused)*368640+40*n['items'] and n['d2h']>0,'projection transfer evidence')
                if k.direct_handoff:
                    need(h['mode']=='direct_resident_binding' and h['frame_bytes']==368640 and h['handoff_h2d']==h['handoff_d2h']==0 and
                         h['reference_sha256']==e['reference_sha256'] and identity(h['source_sha256'],64),'direct handoff evidence')
                else:need(h['context_destroyed']==1,'handoff close evidence')
                self.h2d+=n['h2d'];self.d2h+=n['d2h'];self.ref_reuses+=reused
        return dict(projection=work,entropy=dict(ec,payload_sha256=entropy['payload_sha256']),filters=filters)

    def finish(self,context):
        k=self.k;r=context.get('rd_reuse_report');p=context.get('prediction_reuse_report');w=context.get('resident_window_report')
        if k.rd_reuse:
            need(r is not None,'residual reuse evidence missing');c=counts(r,('regions','logical_calls','physical_calls','hits','peak_entries'))
            need(c['regions']==self.regions and c['logical_calls']==self.logical==c['physical_calls']+c['hits'] and c['physical_calls']>=self.regions and c['peak_entries']<=12,'residual reuse accounting')
        else:need(r is None,'unexpected residual reuse evidence')
        if k.prediction_reuse:
            need(p is not None,'prediction reuse evidence missing');c=counts(p,('regions','integer_hits','subpel_hits','peak_entries'))
            need(c['regions']==self.regions and c['integer_hits']+c['subpel_hits']==self.logical and c['peak_entries']<=12,'prediction reuse accounting')
        else:need(p is None,'unexpected prediction reuse evidence')
        if k.resident_window!=1:
            need(w is not None,'resident window evidence missing');c=counts(w,('window','frames','windows','context_destroyed','reference_reuses','h2d','d2h'))
            need(c==dict(window=k.resident_window,frames=self.inter,windows=self.windows,context_destroyed=self.windows,reference_reuses=self.ref_reuses,h2d=self.h2d,d2h=self.d2h),'resident window accounting')
        else:need(w is None,'unexpected resident window evidence')
        need(self.filter_open==0,'unclosed filter window')
        need(not k.gpu_rd_score or self.score_ac>0,'GPU RD work absent')
        return dict(regions=self.regions,logical_residual_calls=self.logical,gpu_ac=self.score_ac)
