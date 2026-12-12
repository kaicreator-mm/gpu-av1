"""Read-only verification of the inherited generated-CLI diagnostic receipt.
This does not run a decoder, encode, reserve attempts, or grant physical authority.
"""
import argparse
import hashlib
import json
import struct
from pathlib import Path
from measurement import SOURCES, digest, interval_union, require, sha
from frame_trace import frame_trace
from device_timing import score_timing, summarize_score

def file_sha(p):
    with p.open('rb') as f:
        return hashlib.file_digest(f,'sha256').hexdigest()

def read_json(p):
    return json.loads(p.read_text())

def scan_ivf(path, rows):
    with path.open('rb') as f:
        require(f.read(32)==struct.pack('<4sHH4sHHIIII',b'DKIF',0,32,b'AV01',1920,1080,30,1,360,0),'IVF header')
        total=0
        for i,row in enumerate(rows):
            head=f.read(12)
            require(len(head)==12,'packet header')
            size,pts=struct.unpack('<IQ',head)
            require(0<size<=50000 and pts==i and row['bits']==size*8,'packet size/PTS')
            packet=f.read(size)
            require(len(packet)==size and hashlib.sha256(packet).hexdigest()==row['packet_sha256'],'packet identity')
            total+=size
        require(not f.read(1),'trailing packet data')
    return total

def collect(stage, manifest, source, arm, manifest_sha, *, require_trace=False):
    stage=Path(stage); manifest=Path(manifest)
    require(source in SOURCES and arm in ('A','B') and sha(manifest_sha),'admitted identity')
    require(file_sha(manifest)==manifest_sha,'manifest file drift')
    c=read_json(manifest); cid=digest(c); n=2 if arm=='A' else 3
    require(c['schema']=='gpu-av1.d01.cli.generated.v1' and c['source_mode']=='raw' and c['source_sha256']==c['normalized_sha256']==SOURCES[source] and c['frames']==360 and c['qindex']==208 and c['gop']==120 and c['gpu_sessions']==n,'manifest strategy')
    enc=stage/'encode'; rp=enc/'report.json'; zp=stage/'encode.resource.json'; lp=enc/'frames.jsonl'; ip=enc/'selected.ivf'
    r=read_json(rp); z=read_json(zp); x=r['context']
    require(r['status']=='SCOPED_STREAM_DIAGNOSTIC' and r['product_qualified'] is False and r['dual_decoder_exact'] is True and r['frames']==360 and r['keys']==[0,120,240],'stream seal')
    require(x['formal_authority'] is False and x['cli_manifest_id']==cid and x['source_sha256']==SOURCES[source] and x['qindex']==208 and x['gop']==120 and x['gpu_sessions']==n,'stream lineage')
    require(z['formal_authority'] is False and z['status']=='SCOPED_RESOURCE_PASS' and z['exit_code']==0 and z['monitor_errors']==[] and z['step']['cli_manifest_id']==cid,'resource terminal')
    require(file_sha(ip)==r['ivf_sha256'] and file_sha(lp)==r['ledger_sha256'] and sha(r['recon_sha256']),'sealed artifact hashes')
    rows=[json.loads(line) for line in lp.read_text().splitlines()]
    require(len(rows)==360,'ledger extent')
    execution=x['execution']; require(len(execution)==3,'GOP count')
    wall=x['wall_ns']; require(type(wall) is int and wall>0,'wall')
    semantic=[]; workers=[]; raw_pins={}
    for i,e in enumerate(execution):
        require(e['gop']==i and 0<=e['lane']<n and 0<e['start_ns']<e['end_ns']<=e['committed_ns'],'GOP timeline')
        if i: require(e['committed_ns']>=execution[i-1]['committed_ns'],'ordered commit')
        gp=enc/f'gop-{i:05d}.json'; h=file_sha(gp)
        require(h==e['receipt_sha256'],'worker receipt hash')
        raw_pins[gp.name]=h
        g=read_json(gp); d=g['report']['context']['device']
        require(g['job']['gop']==i and g['job']['frames']==120 and g['job']['qindex']==208 and d['context_destroyed'] is True and d['cleanup_errors']==[],'worker terminal')
        require(d['buffer_transaction']['state']=='retired' and d['resident_source']['retired'] is True,'resident lifetime')
        counters={k:d[k] for k in ('upload_bytes','download_bytes','launches','device_plus_scratch','wall_ms')}
        for k in ('upload_bytes','download_bytes','launches','device_plus_scratch'):
            require(type(counters[k]) is int and counters[k]>=0,'counter domain')
        workers.append(dict(gop=i,lane=e['lane'],duration_ns=e['end_ns']-e['start_ns'],ordered_publish_wait_ns=e['committed_ns']-e['end_ns'],score_provider=counters,motion=g['report']['context']['motion'],planner_ns=d['score_scheduler']['plan_ns'],peak_groups=d['score_scheduler']['peak_groups'],score_event_timing=score_timing(d) if 'stage_timing' in d else None))
    for i,row in enumerate(rows):
        require(row['index']==i and row['key']==(i%120==0) and all(sha(row[k]) for k in ('packet_sha256','recon_sha256')),'frame identity')
        ev=row['evidence']; require(ev['gop']==i//120 and ev['local_index']==i%120 and ev['receipt_sha256']==execution[i//120]['receipt_sha256'],'frame execution lineage')
        semantic.append({k:row[k] for k in ('index','key','bits','packet_sha256','recon_sha256')})
    payload=scan_ivf(ip,rows)
    intervals=[(e['start_ns'],e['end_ns']) for e in execution]; union=interval_union(intervals)
    require(max(e['committed_ns'] for e in execution)-min(e['start_ns'] for e in execution)<=wall and union<=wall,'timeline wall reconciliation')
    gw=z['gpu_window']; samples=gw['samples']
    require(len(samples)>=2 and all(a['monotonic_ns']<b['monotonic_ns'] for a,b in zip(samples,samples[1:])),'GPU sample timeline')
    require(gw['budget']==[n,n<<30] and gw['peak_processes']==max(s['processes'] for s in samples)==n and gw['peak_bytes']==max(s['bytes'] for s in samples)<=n<<30,'GPU envelope')
    # The exact pinned PanelHost checks gpu_idle() AFTER the monitoring
    # thread joins and before SCOPED_RESOURCE_PASS. A periodic last sample
    # may precede teardown; do not confuse it with that terminal gate.
    require(z['after']['swap_current']==0 and z['after']['swap_max']==0,'resource release')
    periodic_tail_idle=samples[-1]['bytes']==samples[-1]['processes']==0
    window=z['window']
    unknown={k:{'value':None,'reason':v} for k,v in {
      'service_ns':'requires external exact service timing receipt',
      'y_psnr':'requires source-bound independent quality receipt',
      'frame_commit_latency':'ledger frame timestamps are absent; GOP publication only',
      'cpu_utilization':'host samples contain memory/swap not CPU time',
      'task_queue_wait':'score peak groups is not timestamped queue delay',
      'transfer_intervals':'provider totals, no correlated CUDA event intervals',
      'gpu_utilization':'historical sample may contain only memory/process count',
      'terminal_credits':'no full neutral credit trace',
    }.items()}
    trace_present=any('a01_dispatch_clock' in e for e in execution) or any('a01_parent_publish_begin_ns' in r['evidence'] for r in rows)
    require(not require_trace or trace_present,'missing mandatory frame/GOP trace')
    trace=frame_trace(rows,execution) if trace_present else None
    if trace is not None:
        unknown.pop('frame_commit_latency')
        unknown['task_queue_wait']['reason']='GOP dispatch/consume waits observed; fine-grained score task queue timestamps absent'
    score_present=any(w['score_event_timing'] is not None for w in workers)
    require(not require_trace or score_present,'missing mandatory CUDA score event timing')
    score_summary=summarize_score(workers) if score_present else None
    if all(type(s.get('utilization_gpu')) is int and 0<=s['utilization_gpu']<=100 for s in samples):
        unknown.pop('gpu_utilization')
        gpu_sample_mean=sum(s['utilization_gpu'] for s in samples)/len(samples)
    else: gpu_sample_mean=None
    return dict(status='SEALED_DIAGNOSTIC_READBACK_ONLY',manifest=manifest_sha,source_sha256=SOURCES[source],frames=360,ivf_sha256=r['ivf_sha256'],recon_sha256=r['recon_sha256'],ledger_sha256=r['ledger_sha256'],semantic_ledger_sha256=digest(semantic),payload_bytes=payload,encode_merge_ns=wall,encode_merge_fps=360e9/wall,worker_interval_union_ns=union,worker_interval_sum_ns=sum(b-a for a,b in intervals),workers=workers,gpu_peak_bytes=gw['peak_bytes'],gpu_sample_mean=gpu_sample_mean,gpu_sample_count=len(samples),periodic_tail_idle=periodic_tail_idle,terminal_idle_proof='pinned PanelHost SCOPED_RESOURCE_PASS after gpu_idle',host_swap_in_pages=window['swap_in_pages'],host_swap_out_pages=window['swap_out_pages'],diagnostic_swapin_exception=window.get('diagnostic_swapin_exception',False),strict_no_active_swap=window['swap_in_pages']==window['swap_out_pages']==0,report_sha256=file_sha(rp),resource_sha256=file_sha(zp),worker_receipt_sha256=raw_pins,host_trace=trace,score_timing=score_summary,unknown=unknown,physical_qualification=False,formal_authority=False)

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('stage');p.add_argument('manifest');p.add_argument('source',choices=SOURCES);p.add_argument('arm',choices=('A','B'));p.add_argument('manifest_sha')
    a=p.parse_args()
    print(json.dumps(collect(a.stage,a.manifest,a.source,a.arm,a.manifest_sha),sort_keys=True,allow_nan=False))
