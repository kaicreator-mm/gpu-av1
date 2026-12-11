"""Bounded three-lane scene-aware diagnostic. One monitored outer lease."""
import argparse,json,os,signal,subprocess,sys,time
from pathlib import Path
from schedule_portfolio import need,digest
from stream_output import StreamOutput,digest_file
from wide_pipeline import exclusive_json
from wide_gop import WIDTH,HEIGHT,FPS
from expanded_dual import config,bind_parent,inherited_lease
from expanded_source import SOURCE_SHA
from scene_capacity4_windows import inventory,window,prefix,layout,binding
from scene_split_lane import run_window
from scene_fast_merge import merge
from expanded_executor import verify_compute,verify_native

def lane(path,out,cpu,parent):
    bind_parent(parent);inherited_lease()
    need(cpu in (0,1,2,3) and os.sched_getaffinity(0)=={0,1,2,3},'scene lane envelope')
    c=config(path);need(os.environ.get('R5_D01_SCENE_FAST')==binding(c),'scene lane binding')
    os.sched_setaffinity(0,{cpu})
    for i in layout()[cpu]:
        root=out/f'window-{i:05d}';start=time.monotonic_ns();r=run_window(c,root,i,cpu,capacity4=True);end=time.monotonic_ns()
        exclusive_json(root/'result.json',dict(cpu=cpu,parent=parent,window=window(i),start_ns=start,end_ns=end,report_sha256=digest_file(root/'encoded/report.json'),manifest_id=digest(c)))

def read_window(c,root,i,parent):
    s=window(i);e=json.loads((root/'result.json').read_text());d=root/'encoded'
    need(e['cpu']==s['cpu'] and e['parent']==parent and e['window']==s and e['manifest_id']==digest(c) and 0<e['start_ns']<e['end_ns'],'scene window receipt')
    need(digest_file(d/'report.json')==e['report_sha256'],'scene report pin')
    r=json.loads((d/'report.json').read_text());x=r['context'];n=s['frames']
    need(r['frames']==n and r['keys']==[0] and r['dual_decoder_exact'] is True and r['product_qualified'] is False and x['cli_manifest_id']==digest(c) and x['exact_prefix_frames']==n and x['native_dc36']==(i in (2,3)),'scene terminal identity')
    verify_compute(x,n,s['segment_sha256'],scene_window=s,native_dc36=i in (2,3),split_key155=True,split_capacity4=True);verify_native(x,c['expanded'])
    need(digest_file(d/'selected.ivf')==r['ivf_sha256'] and digest_file(d/'frames.jsonl')==r['ledger_sha256'],'scene assets')
    rows=[json.loads(a) for a in (d/'frames.jsonl').read_text().splitlines()]
    need(len(rows)==n and all(a['index']==j and a['key']==(j==0) for j,a in enumerate(rows)),'scene ledger extent')
    need(all(all(a[k]==b[k] for k in ('index','key','bits','packet_sha256','recon_sha256')) for a,b in zip(rows,prefix(i))),'scene prefix readback')
    return e,rows

def worker(path,out,parent):
    bind_parent(parent);inherited_lease()
    from panel_host import cgroup,check_limits,stable_limits,gpu_idle
    from wide_persistent import Timing
    from wide_pair import pin_files
    c=config(path);inv=inventory();before=cgroup();check_limits(before,cpus=(0,1,2,3))
    need(os.environ.get('R5_D01_SCENE_FAST')==binding(c),'scene worker binding')
    gpu_idle();paths=pin_files(c['assets'])
    sink=StreamOutput(out,width=WIDTH,height=HEIGHT,fps=FPS,frames=360,packet_cap=50000,context=dict(scope='scene-aware BBB360 key155 split diagnostic',formal_authority=False,source_sha256=SOURCE_SHA,inventory=inv,manifest_id=digest(c),binding=binding(c),gpu_sessions=4))
    start=time.monotonic_ns();children=[];commits=[];timing=Timing()
    try:
        for cpu in range(4):
            with (out/f'lane-{cpu}.log').open('xb') as log:
                p=subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),'lane','--manifest',str(path),'--out',str(out),'--parent',str(os.getpid()),'--cpu',str(cpu)],stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            children.append(p)
        for i,s in enumerate(inv['windows']):
            root=out/f'window-{i:05d}'
            while not (root/'result.json').is_file():
                need(all(p.poll() in (None,0) for p in children) and time.monotonic_ns()-start<900_000_000_000,'scene lane failure or timeout')
                need(children[s['cpu']].poll() is None,'scene missing receipt')
                time.sleep(.1)
            e,rows=read_window(c,root,i,os.getpid())
            need(start<=e['start_ns']<e['end_ns']<=time.monotonic_ns(),'scene worker clock')
            merge(sink,root/'encoded',rows,paths['ffmpeg'],s['first'],timing,i);commits.append(dict(e,committed_ns=time.monotonic_ns()))
        need(all(p.wait(timeout=10)==0 for p in children),'scene lane completion')
        gpu_idle();stable_limits(before,cgroup(),cpus=(0,1,2,3));need(inventory()==inv and timing.n==360,'scene terminal source/timing')
        first=[commits[v[0]] for v in layout()]
        need(max(e['start_ns'] for e in first)<min(e['end_ns'] for e in first),'scene physical overlap')
        sink.context.update(execution=commits,wall_ns=time.monotonic_ns()-start,peak_cpb_bits=timing.peak_bits,peak_decoder_pool=timing.peak_pool)
        return sink.seal(ffmpeg=str(paths['ffmpeg']),ffprobe=str(paths['ffprobe']),timeout=60)
    except BaseException:
        for p in children:
            if p.poll() is None:
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
        for p in children:p.wait()
        sink.abort();raise

def service(path,out,witness):
    from panel_host import PanelHost,load_witness
    from unittest.mock import patch
    from scene_utilization import sampled_gpu,summary
    c=config(path);inv=inventory();need(os.sched_getaffinity(0)=={0,1,2,3} and os.environ.get('R5_D01_SCENE_FAST')==binding(c),'scene service admission')
    out.mkdir(mode=0o700);host=PanelHost(load_witness(witness),timeout=900,diagnostic_cpus=(0,1,2,3),scoped_long_frames=360,gpu_budget=(4,4<<30),scene_capacity4=True)
    with host.lease():
        host.admit(dict(cli_manifest_id=digest(c),scope='scene capacity4 BBB360',source_sha256=SOURCE_SHA,scene_binding=binding(c)))
        with patch('panel_host.gpu_sample',sampled_gpu),(out/'encode.log').open('xb') as log:host.invoke([sys.executable,'-B',str(Path(__file__).resolve()),'worker','--manifest',str(path),'--out',str(out/'encoded'),'--parent',str(os.getpid())],log)
        r=json.loads((out/'encoded/report.json').read_text());z=json.loads((out/'encode.resource.json').read_text());w=z['gpu_window'];x=r['context']
        need(r['frames']==360 and r['keys']==[s['first'] for s in inv['windows']] and r['dual_decoder_exact'] is True and r['product_qualified'] is False and x['inventory']==inv and x['binding']==binding(c),'scene final identity')
        need(z['status']=='SCOPED_RESOURCE_PASS' and z['exit_code']==0 and z['step']['scene_binding']==binding(c) and w['peak_processes']==4 and 0<w['peak_bytes']<=4<<30,'scene final resource')
        need(digest_file(out/'encoded/selected.ivf')==r['ivf_sha256'] and digest_file(out/'encoded/frames.jsonl')==r['ledger_sha256'],'scene final assets')
        from scene_capacity4_windows import reference
        base=reference();need(r['ivf_sha256']==base['ivf_sha256'] and r['recon_sha256']==base['recon_sha256'],'capacity exact stream')
        os.link(out/'encoded/selected.ivf',out/'selected.ivf')
        result=dict(utilization=summary(w['samples']),status='SCENE_CAPACITY4_360_PASS',formal_authority=False,frames=360,keys=r['keys'],wall_ns=x['wall_ns'],fps=360e9/x['wall_ns'],peak_gpu_bytes=w['peak_bytes'],report_sha256=digest_file(out/'encoded/report.json'),resource_sha256=digest_file(out/'encode.resource.json'),ivf_sha256=r['ivf_sha256'])
        exclusive_json(out/'comparison.json',result);print(json.dumps(result,sort_keys=True),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=('inspect','service','worker','lane'));p.add_argument('--manifest',type=Path,required=True);p.add_argument('--out',type=Path);p.add_argument('--witness',type=Path);p.add_argument('--parent',type=int);p.add_argument('--cpu',type=int);a=p.parse_args()
    if a.mode=='inspect':print(json.dumps(dict(inventory=inventory(),binding=binding(config(a.manifest))),sort_keys=True))
    elif a.mode=='service':service(a.manifest.resolve(),a.out.resolve(),a.witness)
    elif a.mode=='worker':worker(a.manifest,a.out,a.parent)
    else:lane(a.manifest,a.out,a.cpu,a.parent)
