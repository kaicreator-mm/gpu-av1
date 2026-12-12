"""Bounded on-disk GOP handoff; parent validates and commits in order."""
import hashlib,json,struct,time
from pathlib import Path
from schedule_portfolio import need,digest
from stream_output import digest_file
from wide_gop import FRAME,WIDTH,HEIGHT,FPS
from wide_persistent import PACKET_CAP

def verify_leaf_metadata(v,l):
    need(v['predictions']==l['plane_consumers'] and v['selected_predictions']==l['snapshots'] and
         0<=v['selected_hashes']<=v['pixel_predictions']<=v['predictions'] and
         v['pixel_predictions']-v['selected_hashes']<=v['predictions']-v['selected_predictions'] and
         v['prefix_checks']>0 and 240*v['prefix_checks']<=v['dense_positions_avoided']<=1008*v['prefix_checks'],'persistent leaf metadata proof')

def verify_resident_anchor(c,job,policy):
    """Explicit C01 composition proof, admitted by caller before publication."""
    need(type(policy) is dict and set(policy)=={"id","packed_sha256"} and identity_policy(policy),"resident anchor handoff policy")
    need(c.get("r7_capacity_policy")==policy and job["lane"]["route"]=="rolling-motion" and
         all(c.get(k) is True for k in ("r7_child_motion","r7_deferred","r7_prepared_launch","r7_anchor_cost","r7_anchor_correlation","r7_queued_result")) and
         not c.get("r7_hybrid_small_cpu") and c.get("r7_packed_anchor_sha256")==policy["packed_sha256"],"resident anchor policy binding")
    d=c["device"];w=d["score_scheduler"];o=c["ordered_io"];cost=c["r7_anchor_cost_overlap"];a=c["native_anchor"]
    need(w["dispatches"]=={"cuda.sm70.resident_source":w["waves"]} and w["enqueued"]==w["collected"]==w["waves"] and
         not w["outstanding"] and not w["failed"] and w["state"]=="ready" and
         d["buffer_transaction"]["state"]=="retired" and d["buffer_transaction"]["completed"]==w["waves"],"resident anchor retirement")
    need(o["queued_downloads"]==w["waves"]==d["frontier_batches"] and o["queued_download_bytes"]>0 and
         o["pinned_host_bytes"]==3207384 and o["context_destroyed"] is True,"resident queued IO proof")
    need(a["packed_inter_calls"]==a["inter_calls"]>0 and cost["prepared"]==cost["reused"]>0 and
         cost["samples"]>0 and cost["samples"]==sum(cost[k] for k in ("bracketed_first_costs","already_done","marker_not_ready","ambiguous")) and
         0<=cost["peak_cache"]<=9,"resident independent cost proof")
    need(d["partition_motion_gpu"]["integer_strategy"]=="r7_child_reuse","resident child motion proof")
    return 3207384

def identity_policy(policy):
    from schedule_portfolio import identity
    return identity(policy["id"],64) and identity(policy["packed_sha256"],64)

def consume(root,job,sink,index,*,timing=None,resident_anchor_policy=None):
    root=Path(root);n=job['frames'];enc=root/'encoded'
    rp=root/'result.json';report=enc/'report.json'
    need(0<rp.stat().st_size<=65536 and 0<report.stat().st_size<=64*1024*1024,'persistent report bounds')
    r=json.loads(rp.read_text())
    need(r['job_id']==digest(job) and r['report_sha256']==digest_file(report),'persistent worker identity')
    need(type(r['start_ns']) is int and type(r['end_ns']) is int and r['end_ns']>r['start_ns'],'persistent worker clock')
    d=json.loads(report.read_text());c=d['context'];gpu=job['lane']['route']!='rolling-cpu'
    need(d['frames']==n and d['keys']==[0] and d['dual_decoder_exact'] is True and d['product_qualified'] is False,'persistent worker proof')
    need(c['job_id']==digest(job) and c['qindex']==job['qindex'] and c['gop']==120 and c['source_sha256']==job['source_sha256'] and c['inter_frames']==n-1,'persistent worker binding')
    need(c.get('batch_score',False)==job.get('batch_score',False),'persistent batch identity')
    pin=job.get('entropy_pin')
    if pin is not None:
        e=c['native_entropy'];need(e['library_sha256']==pin['sha256'] and e['frames']==n and e['symbols']>0 and e['payload_bytes']>0,'persistent native entropy proof')
    else:need('native_entropy' not in c,'unexpected entropy proof')
    coeff=job.get('coeff_pin')
    if coeff is not None:
        v=c['native_coeff'];need(v['library_sha256']==coeff['sha256'] and v['calls']>0 and v['symbols']>0,'persistent native coefficient proof')
    else:need('native_coeff' not in c,'unexpected coefficient proof')
    cost=job.get('cost_pin')
    if cost is not None:
        v=c['native_cost'];need(v['library_sha256']==cost['sha256'] and 0<v['expanded_calls']<=v['cost_calls']==v['compact_rate_calls'] and 0<v['expanded_symbols']<=v['cost_symbols'],'persistent native cost proof')
    else:need('native_cost' not in c,'unexpected cost proof')
    scale=job.get('key_rd_scale',1);inter_scale=job.get('inter_rd_scale',1)
    need(c.get('key_rd_scale',1)==scale and c.get('inter_rd_scale',1)==inter_scale,'persistent key RD identity')
    if scale!=1:
        v=c['key_rd'];need(scale==64 and job['qindex']==v['qindex']==8 and v['scale']==scale and v['frames']==n and v['key_frames']==1 and v['inter_frames']==n-1 and v['base_lambda']>0 and v['key_lambda']==scale*v['base_lambda'] and v['inter_scale']==inter_scale and inter_scale in (1,64) and v['inter_lambda']==inter_scale*v['base_lambda'],'persistent key RD proof')
    else:need('key_rd' not in c,'unexpected key RD proof')
    need(c.get('stream_ordered_io',False)==job.get('stream_ordered_io',False),'persistent ordered IO identity')
    if resident_anchor_policy is not None:
        need(job.get('stream_ordered_io') is True,'resident anchor ordered route')
        pinned_bytes=verify_resident_anchor(c,job,resident_anchor_policy)
    else:
        need('r7_capacity_policy' not in c,'unexpected resident anchor policy')
        pinned_bytes=3133440
    if job.get('stream_ordered_io'):
        o=c['ordered_io'];device=c['device'];need(o['context_destroyed'] is True and o['pinned_host_bytes']==pinned_bytes and o['upload_bytes']==device['upload_bytes'] and o['uploads']>0 and o['memsets']>0 and o['done_waits']>0,'persistent ordered IO proof')
    else:need('ordered_io' not in c,'unexpected ordered IO proof')
    need(c.get('leaf_metadata',False)==job.get('leaf_metadata',False),'persistent leaf metadata identity')
    if job.get('leaf_metadata'):verify_leaf_metadata(c['leaf_metadata_stats'],c['leaf_reuse_stats'])
    else:need('leaf_metadata_stats' not in c,'unexpected leaf metadata proof')
    need(c.get('motion_dedup',False)==job.get('motion_dedup',False),'persistent motion dedup identity')
    if job.get('motion_dedup'):
        v=c['motion_dedup_stats'];l=c['leaf_reuse_stats'];need(v['leaves']==l['leaves'] and v['leaves']<=v['unique']<=v['requested']<=3*v['leaves'] and v['requested']==v['unique']+v['avoided'] and v['unique']==l['header_reuses'],'persistent motion dedup proof')
    else:need('motion_dedup_stats' not in c,'unexpected motion dedup proof')
    need(c.get('leaf_reuse',False)==job.get('leaf_reuse',False),'persistent leaf reuse identity')
    if job.get('leaf_reuse'):
        v=c['leaf_reuse_stats'];need(v['snapshots']==3*v['leaves']>0 and v['plane_consumers']==3*v['header_reuses']==v['snapshots']+v['avoided_extractions'] and 0<=v['avoided_extractions']<=2*v['snapshots'],'persistent leaf reuse proof')
    else:need('leaf_reuse_stats' not in c,'unexpected leaf reuse proof')
    need(c.get('anchor_reuse',False)==job.get('anchor_reuse',False),'persistent anchor identity')
    if job.get('anchor_reuse'):
        a=c['native_anchor'];need(a['qindex']==job['qindex'] and a['projection']==c['cpu_hardware']['projection_variant'] and a['calls']==a['intra_calls']+a['inter_calls']>0,'persistent native anchor proof')
    else:need('native_anchor' not in c,'unexpected native anchor proof')
    need(c.get('motion_trials',False)==job.get('motion_trials',False),'persistent motion trial identity')
    if 'cpu_projection' in job:
        projection=job['cpu_projection']
        need(projection in ('reference','avx2') and c['cpu_projection']==projection and c['cpu_hardware']['projection_variant']=='cpu.'+('avx2' if projection=='avx2' else 'scalar')+'.project_ac','persistent CPU projection proof')
    need(c.get('byte_pixels',False)==job.get('byte_pixels',False),'persistent byte pixels identity')
    need(c.get('compact_prediction',False)==job.get('compact_prediction',False),'persistent compact prediction identity')
    need(c.get('shared_source',False)==job.get('shared_source',False),'persistent shared source identity')
    need(c.get('resident_score',False)==job.get('resident_score',False),'persistent resident identity')
    if gpu:
        a=c['device'];e=a['frame_epoch'];need(a['context_destroyed'] is True and not a['cleanup_errors'] and a['ac']>0 and e['published']==n and e['last_epoch']==n-1 and e['active'] is None and e['rolling_inter']==n-1,'persistent device proof')
        if job['lane']['route']=='rolling-motion':
            from wide_rolling import verify_motion
            need(c['motion']==verify_motion(a,n-1,job.get('shared_source',False),job.get('compact_prediction',False)),'persistent motion proof')
        if job.get('resident_score'):
            v=a['resident_source'];need(v['uploads']==n and v['retired'] is True and v['active'] is None and not v['failed'] and v['groups']>0 and v['source_bytes_avoided']>v['upload_bytes'],'persistent resident proof')
        else:need(a.get('resident_source') is None,'unexpected resident proof')
        if job.get('motion_trials'):
            v=a['score_scheduler'];need(3<v['peak_groups']<=9 and v['candidates']<=18*v['waves'],'persistent multi-motion work proof')
        if job.get('batch_score'):
            b=c['batch_binding'];need(b['groups']==e['admitted_frontier_groups'] and a['frontier_saved_launches']>0 and a['frontier_batches']>0,'persistent batch proof')
        else:need('batch_binding' not in c,'unexpected batch proof')
    else:need('device' not in c,'unexpected persistent GPU')
    ivf=enc/'selected.ivf';recon=root/'recon.yuv';journal=enc/'frames.jsonl'
    need(ivf.stat().st_size<=32+n*(12+PACKET_CAP) and recon.stat().st_size==n*FRAME and journal.stat().st_size<=n*65536,'persistent spool extent')
    need(digest_file(ivf)==d['ivf_sha256'] and digest_file(recon)==d['recon_sha256'] and digest_file(journal)==d['ledger_sha256'],'persistent spool pins')
    receipt=sink.out/f"gop-{job['gop']:05d}.json"
    with receipt.open('x') as f:json.dump(dict(job=job,report=d,worker=r),f,sort_keys=True,allow_nan=False)
    h=digest_file(receipt)
    with ivf.open('rb') as f,recon.open('rb') as y,journal.open('r') as j:
        need(f.read(32)==struct.pack('<4sHH4sHHIIII',b'DKIF',0,32,b'AV01',WIDTH,HEIGHT,FPS,1,n,0),'persistent IVF header')
        for i in range(n):
            size,pts=struct.unpack('<IQ',f.read(12));need(pts==i and 0<size<=PACKET_CAP,'persistent packet')
            packet=f.read(size);shown=y.read(FRAME);row=json.loads(j.readline(65537))
            need(len(packet)==size and len(shown)==FRAME and row['index']==i and row['key']==(i==0),'persistent ordered frame')
            need(hashlib.sha256(packet).hexdigest()==row['packet_sha256'] and hashlib.sha256(shown).hexdigest()==row['recon_sha256'],'persistent per-frame proof')
            evidence=dict(gop=job['gop'],local_index=i,receipt_sha256=h,worker_frame=row['evidence'])
            if timing is not None:
                w=row['evidence'];local=w['timing'];slots=w['slots']
                need(type(local['related_bytes']) is int and 128<local['related_bytes']<=len(packet) and local['packet_bytes']==len(packet),'persistent local timing binding')
                need(len(slots)==8 and all(type(v) is int and 0<=v<=i for v in slots),'persistent local slot lineage')
                need(row['key'] is False or slots==[0]*8,'persistent key refresh')
                global_proof=timing.admit(index+i,packet,local['related_bytes'])
                timing.commit(index+i,[index+v for v in slots])
                evidence['global_timing']=global_proof
            if __import__('os').environ.get('R6_A01_TRACE','0')=='1':
                evidence['a01_parent_publish_begin_ns']=time.monotonic_ns()
            sink.append_committed(index+i,packet,shown,row['key'],evidence=evidence)
        need(f.read(1)==y.read(1)==b'' and j.read(1)=='','persistent spool EOF')
    return dict(gop=job['gop'],lane=job['lane_id'],start_ns=r['start_ns'],end_ns=r['end_ns'],committed_ns=time.monotonic_ns(),receipt_sha256=h)
