"""One scoped inherited 1080p CPU/SM70 pair, not D01 task admission.
Run only in the existing exclusive V100 resource service, with explicit pins.
"""
import argparse
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from schedule_portfolio import need, identity
from stream_output import digest_file
from wide_gop import calibration, native_encoder, stitch, FRAME, groups


def prefix_digest(path, frames):
    groups(frames)
    h=hashlib.sha256()
    with path.open('rb') as f:
        for _ in range(frames):
            b=f.read(FRAME);need(len(b)==FRAME,'prefix extent');h.update(b)
    return h.hexdigest()


def pin_files(pins):
    need(type(pins) is dict and set(pins)=={'native','motion','cubin','ffmpeg','ffprobe'},'exact wide asset roles')
    paths={}
    for name,entry in pins.items():
        need(type(entry) is dict and set(entry)=={'path','sha256'} and identity(entry['sha256'],64),'wide asset pin')
        p=Path(entry['path']);need(p.is_absolute() and p.resolve()==p and p.is_file(),'wide asset path')
        need(digest_file(p)==entry['sha256'],'wide asset drift: '+name);paths[name]=p
    for name in ('ffmpeg','ffprobe'):
        need(Path(shutil.which(name)).resolve()==paths[name],'decoder path drift')
    return paths


def run_route(manifest,family,frames,pins,out,route,*,timeout=120,graph_pins=None,filter_pin=None,gpu_filters=False):
    need(route in ('cpu','sm70','rolling-cpu','rolling-sm70','rolling-frontier','rolling-graph-cpu','rolling-graph-sm70'),'explicit wide route')
    need(not any(v!='0' for k,v in os.environ.items() if k.startswith('GPU_AV1_EXPERIMENTAL_')),'wide baseline experimental flags')
    need(os.environ.get('OMP_NUM_THREADS')=='1' and os.sched_getaffinity(0)=={0},'wide baseline CPU scope')
    paths=pin_files(pins);source,lineage=calibration(manifest,family,frames)
    expected=prefix_digest(source,frames)
    rolling=route.startswith('rolling-');frontier=route=='rolling-frontier';gpu=route.endswith('sm70') or frontier
    graph=route.startswith('rolling-graph-');need(graph==(graph_pins is not None),'explicit graph asset roles')
    need(not graph or 'resident' not in graph_pins or gpu,'resident GPU route required')
    need(type(gpu_filters) is bool and (not gpu_filters or gpu and filter_pin is not None),'explicit GPU filter route')
    need(filter_pin is None or rolling,'filter requires rolling route')
    cubin=paths['cubin'].read_bytes() if gpu else None
    if rolling:
        from wide_rolling import native_rolling_encoder
        encoder,pad=native_rolling_encoder(paths['native'],cubin,frontier=frontier,graph_pins=graph_pins,filter_pin=filter_pin,gpu_filters=gpu_filters)
    else:encoder,pad=native_encoder(paths['native'],paths['motion'],cubin)
    flag='GPU_AV1_EXPERIMENTAL_FRONTIER';old=os.environ.get(flag)
    try:
        if frontier:os.environ[flag]='1'
        with source.open('rb') as f:
            r=stitch(f,out,frames=frames,context=dict(calibration=lineage,expected_prefix_sha256=expected,assets=pins,**({'graph_assets':graph_pins} if graph else {}),**({'filter_asset':filter_pin,'filter_provider':'native-sm70-visible' if gpu_filters else 'native-cpu-visible'} if filter_pin is not None else {})),encode=encoder,pad=pad,gpu=gpu,rolling=rolling,frontier=frontier,graph=graph,filtered=filter_pin is not None,timeout=timeout)
    finally:
        if old is None:os.environ.pop(flag,None)
        else:os.environ[flag]=old
    need(r['context']['source_prefix_sha256']==expected and prefix_digest(source,frames)==expected,'wide source prefix drift')
    pin_files(pins)
    return r


def read_attempt(root):
    root=Path(root);r=json.loads((root/'report.json').read_text());c=r['context'];n=r['frames'];sizes=groups(n)
    need(r['dual_decoder_exact'] is True and r['product_qualified'] is False and c['gop_sizes']==sizes,'wide attempt authority/extent')
    need(digest_file(root/'selected.ivf')==r['ivf_sha256'] and digest_file(root/'frames.jsonl')==r['ledger_sha256'],'wide artifact drift')
    rows=[json.loads(x) for x in (root/'frames.jsonl').read_text().splitlines()];need(len(rows)==n,'wide journal extent')
    logical=[];i=0;ac=0;keys=[];rolling=c['route'].startswith('wide-rolling-');graph=c['route'].startswith('wide-rolling-graph-');filtered='filter_asset' in c
    for g,size in enumerate(sizes):
        p=root/f'gop-{g:03d}.json';h=digest_file(p);rec=json.loads(p.read_text());d=rec['metrics']['device']
        need((rec['gop'],rec['first'],rec['frames'])==(g,i,size),'wide GOP identity')
        need(len(rec['ledger']['frames'])==size,'wide GOP ledger')
        if c['route'] in ('legacy-wide-gpu','wide-rolling-gpu','wide-rolling-frontier','wide-rolling-graph-gpu'):
            need(d is not None and d['context_destroyed'] is True and not d['cleanup_errors'] and type(d['ac']) is int and d['ac']>0,'wide GPU proof');ac+=d['ac']
        else:need(c['route'] in ('legacy-wide-cpu','wide-rolling-cpu','wide-rolling-graph-cpu') and d is None,'wide CPU proof')
        if graph:
            from wide_region_graph import verify_graph_frames
            need(rec['metrics']['wide_graph']==verify_graph_frames(rec['ledger']['frames']),'wide graph proof')
        if filtered:
            from wide_filters import verify_filter_frames
            summary=verify_filter_frames(rec['ledger']['frames'])
            need(rec['metrics']['wide_filter']==summary and summary['provider']==c.get('filter_provider','native-cpu-visible'),'wide filter proof')
            if summary['provider']=='native-sm70-visible':
                from wide_gpu_filters import verify_device
                need(rec['metrics']['wide_gpu_filter']==verify_device(d,size),'wide GPU filter proof')
            else:need('wide_gpu_filter' not in rec['metrics'],'unexpected GPU filter proof')
        else:need('wide_filter' not in rec['metrics'],'unexpected filter proof')
        if c['route']=='wide-rolling-frontier':
            f=rec['metrics']['frontier_binding'];need(f['groups']==d['frame_epoch']['admitted_frontier_groups'] and 0<=f['remapped_groups']<=f['groups'] and d['frontier_saved_launches']>0,'wide frontier proof')
        for j in range(size):
            row=rows[i];e=row['evidence'];expected=dict(gop=g,local_index=j,gop_receipt_sha256=h)
            if rolling:
                local=rec['ledger']['frames'][j];expected['rolling']=local['rolling']
                need(local['index']==j and local['key'] is row['key'],'wide rolling ledger identity')
            if filtered:expected['wide_filter']=local['wide_filter']
            need(row['index']==i and type(row['key']) is bool and (row['key'] if j==0 else rolling or not row['key']) and e==expected,'wide journal binding')
            if row['key']:keys.append(i)
            item={k:row[k] for k in ('index','key','packet_sha256','recon_sha256','bits')}
            if rolling:item['rolling']=e['rolling']
            if filtered:item['wide_filter']={k:v for k,v in e['wide_filter'].items() if k!='provider'}
            if graph:
                q=local['wide_graph'];p=q['projection'];item['graph_identity']=dict(entropy=q['entropy'],projection=None if p is None else {k:p[k] for k in ('regions','partial_regions','pool','evaluated','waves','ready','projection_sha256','selected','selected_nonzero_motion')})
            logical.append(item);i+=1
    need(keys==r['keys'] and c['expected_prefix_sha256']==c['source_prefix_sha256'],'wide source/key binding')
    need(type(c['wall_ns']) is int and c['wall_ns']>0,'wide timing')
    return r,logical,ac


def compare_pair(cpu,gpu):
    a,al,ac=read_attempt(cpu);b,bl,bc=read_attempt(gpu);x,y=a['context'],b['context']
    graph=x['route']=='wide-rolling-graph-cpu';rolling=x['route'] in ('wide-rolling-cpu','wide-rolling-graph-cpu')
    need((x['route'],y['route']) in (('legacy-wide-cpu','legacy-wide-gpu'),('wide-rolling-cpu','wide-rolling-gpu'),('wide-rolling-graph-cpu','wide-rolling-graph-gpu')) and ac==0 and bc>0,'wide route evidence')
    need(all(x[k]==y[k] for k in ('calibration','source_prefix_sha256','assets','qindex','gop_sizes','profile')),'wide same input/work scope')
    if graph:need(x['graph_assets']==y['graph_assets'],'wide graph scope drift')
    need(x.get('filter_asset')==y.get('filter_asset'),'wide filter scope drift')
    need(al==bl and all(a[k]==b[k] for k in ('frames','keys','ivf_sha256','recon_sha256')),'wide output parity')
    return dict(status='SCOPED_WIDE_GRAPH_PAIR_ONLY' if graph else 'SCOPED_WIDE_ROLLING_PAIR_ONLY' if rolling else 'SCOPED_INHERITED_WIDE_PAIR_ONLY',frames=a['frames'],ivf_sha256=a['ivf_sha256'],recon_sha256=a['recon_sha256'],gpu_ac=bc,cpu_wall_ns=x['wall_ns'],gpu_wall_ns=y['wall_ns'],formal_authority=False,rolling_graph=graph,rolling_reference=rolling)


def compare_frontier(compact,frontier):
    a,al,ac=read_attempt(compact);b,bl,bc=read_attempt(frontier);x,y=a['context'],b['context']
    need((x['route'],y['route'])==('wide-rolling-gpu','wide-rolling-frontier') and ac==bc and ac>0,'frontier route/work evidence')
    need(all(x[k]==y[k] for k in ('calibration','source_prefix_sha256','assets','qindex','gop_sizes','profile')),'frontier scope drift')
    need(x.get('filter_asset')==y.get('filter_asset'),'wide filter scope drift')
    need(al==bl and all(a[k]==b[k] for k in ('frames','keys','ivf_sha256','recon_sha256')),'frontier output parity')
    return dict(status='SCOPED_WIDE_FRONTIER_PAIR_ONLY',frames=a['frames'],gpu_ac=bc,compact_wall_ns=x['wall_ns'],frontier_wall_ns=y['wall_ns'],ivf_sha256=b['ivf_sha256'],recon_sha256=b['recon_sha256'],formal_authority=False)


if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--manifest',type=Path,required=True);p.add_argument('--family',required=True);p.add_argument('--frames',type=int,required=True);p.add_argument('--pins',type=Path,required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--route',choices=('cpu','sm70','rolling-cpu','rolling-sm70','rolling-frontier','rolling-graph-cpu','rolling-graph-sm70'),required=True)
    p.add_argument('--graph-pins',type=Path);p.add_argument('--filter-pin',type=Path);p.add_argument('--gpu-filters',action='store_true')
    a=p.parse_args();print(json.dumps(run_route(json.loads(a.manifest.read_text()),a.family,a.frames,json.loads(a.pins.read_text()),a.out,a.route,graph_pins=json.loads(a.graph_pins.read_text()) if a.graph_pins else None,filter_pin=json.loads(a.filter_pin.read_text()) if a.filter_pin else None,gpu_filters=a.gpu_filters)))
