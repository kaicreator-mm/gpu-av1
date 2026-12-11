"""Distinct BBB360 closed-GOP diagnostic; three explicit independent lanes."""
import argparse,json,os,signal,subprocess,sys,time
from pathlib import Path
from schedule_portfolio import need,digest
from stream_output import StreamOutput,digest_file
from wide_pipeline import exclusive_json,validate_plan
from wide_gop import WIDTH,HEIGHT,FPS
from expanded_source import verify_source,segment,binding,SOURCE_SHA
from expanded_executor import run_lane,verify_segment_receipt
from expanded_compare import read_completed
from expanded_dual import config,bind_parent,inherited_lease,read_exact,exact_rows,merge,BASE_REPORT

PLAN=dict(lanes=[dict(cpu=i,route='rolling-motion') for i in range(3)],placements=[0,1,2])

def preflight(path):
    c=config(path);inventory=verify_source()
    validate_plan(PLAN,360,{0,1,2},gop=120,gpu_sessions=3)
    return c,inventory

def lane(path,root,i,parent):
    bind_parent(parent);inherited_lease()
    need(os.sched_getaffinity(0)=={0,1,2} and type(i) is int and i in (0,1,2),'expanded distinct lane envelope')
    c=config(path);s=segment(i)
    need(os.environ.get('R5_D01_EXPANDED_DISTINCT')==binding(c,PLAN),'expanded distinct owner binding')
    os.sched_setaffinity(0,{i})
    start=time.monotonic_ns();r=run_lane(c,root/'encoded',context=dict(cli_manifest_id=digest(c)),lane_cpu=i,parallel=True,segment=s)
    end=time.monotonic_ns()
    exclusive_json(root/'result.json',dict(cpu=i,parent=parent,start_ns=start,end_ns=end,segment=s,manifest_id=digest(c),report_sha256=digest_file(root/'encoded'/'report.json')))

def orchestrate(path,base,out,parent):
    bind_parent(parent);inherited_lease()
    from panel_host import cgroup,check_limits,stable_limits,gpu_idle
    from wide_persistent import Timing
    from wide_pair import pin_files
    c,inventory=preflight(path);before=cgroup();check_limits(before,cpus=(0,1,2))
    need(os.environ.get('R5_D01_EXPANDED_DISTINCT')==binding(c,PLAN),'expanded distinct worker binding')
    _,reference=read_exact(base,BASE_REPORT);gpu_idle()
    paths=pin_files(c['assets'])
    sink=StreamOutput(out,width=WIDTH,height=HEIGHT,fps=FPS,frames=360,packet_cap=50000,context=dict(scope='distinct pinned BBB360 expanded32 diagnostic',formal_authority=False,gpu_sessions=3,gop=120,qindex=8,plan=PLAN,plan_id=digest(PLAN),cli_manifest_id=digest(c),source_sha256=SOURCE_SHA,inventory=inventory,baseline_report_sha256=BASE_REPORT))
    children=[];start=time.monotonic_ns();commits=[];timing=Timing()
    try:
        for i in range(3):
            root=out/f'gop-{i:05d}';root.mkdir()
            with (root/'worker.log').open('xb') as log:
                p=subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),'lane','--manifest',str(path),'--out',str(root),'--cpu',str(i),'--parent',str(os.getpid())],stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            children.append((p,root,i))
        for p,root,i in children:
            while True:
                need(all(x.poll() in (None,0) for x,_,_ in children),'expanded distinct child failed')
                need(time.monotonic_ns()-start<900_000_000_000,'expanded distinct timeout')
                if p.poll()==0:break
                time.sleep(.1)
            receipt=json.loads((root/'result.json').read_text());s=segment(i)
            need(receipt['cpu']==i and receipt['parent']==os.getpid() and receipt['segment']==s and receipt['manifest_id']==digest(c) and start<=receipt['start_ns']<receipt['end_ns'],'expanded distinct lane receipt')
            report,rows,_=read_completed(root/'encoded',receipt['report_sha256'],expected_source=s['segment_sha256'])
            verify_segment_receipt(report,c,dict(lanes=[PLAN['lanes'][i]],placements=[0]),s)
            if i==0:exact_rows(reference,rows)
            merge(sink,root/'encoded',rows,paths['ffmpeg'],120*i,timing)
            commits.append(dict(receipt,committed_ns=time.monotonic_ns()))
        gpu_idle();stable_limits(before,cgroup(),cpus=(0,1,2));need(preflight(path)[1]==inventory,'expanded distinct inventory drift')
        need(timing.n==360 and max(r['start_ns'] for r in commits)<min(r['end_ns'] for r in commits),'expanded distinct actual overlap')
        sink.context.update(execution=commits,peak_inflight_gops=3,wall_ns=time.monotonic_ns()-start,peak_cpb_bits=timing.peak_bits,peak_decoder_pool=timing.peak_pool)
        return sink.seal(ffmpeg=str(paths['ffmpeg']),ffprobe=str(paths['ffprobe']),timeout=60)
    except BaseException:
        for p,_,_ in children:
            if p.poll() is None:
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
        for p,_,_ in children:p.wait()
        sink.abort();raise

def service(path,base,out,witness):
    from panel_host import PanelHost,load_witness
    c,inventory=preflight(path)
    need(os.sched_getaffinity(0)=={0,1,2} and os.environ.get('R5_D01_EXPANDED_DISTINCT')==binding(c,PLAN),'expanded distinct service admission')
    need(not out.exists(),'expanded distinct fresh output');out.mkdir(mode=0o700)
    host=PanelHost(load_witness(witness),timeout=900,diagnostic_cpus=(0,1,2),scoped_long_frames=360,gpu_budget=(3,3<<30))
    with host.lease():
        host.admit(dict(cli_manifest_id=digest(c),scope='expanded distinct GOP360',source_sha256=SOURCE_SHA,plan_id=digest(PLAN)))
        with (out/'encode.log').open('xb') as log:
            host.invoke([sys.executable,'-B',str(Path(__file__).resolve()),'worker','--manifest',str(path),'--baseline',str(base),'--out',str(out/'encoded'),'--parent',str(os.getpid())],log)
        r=json.loads((out/'encoded/report.json').read_text());z=json.loads((out/'encode.resource.json').read_text());w=z['gpu_window'];x=r['context']
        need(r['frames']==360 and r['keys']==[0,120,240] and r['dual_decoder_exact'] is True and r['product_qualified'] is False and x['plan_id']==digest(PLAN) and x['cli_manifest_id']==digest(c) and x['inventory']==inventory and x['source_sha256']==SOURCE_SHA,'expanded distinct final stream')
        need(z['status']=='SCOPED_RESOURCE_PASS' and z['exit_code']==0 and z['step']['cli_manifest_id']==digest(c) and z['step']['source_sha256']==SOURCE_SHA and z['step']['plan_id']==digest(PLAN) and w['peak_processes']==3 and 0<w['peak_bytes']<=3<<30,'expanded distinct final resource')
        need(digest_file(out/'encoded/selected.ivf')==r['ivf_sha256'] and digest_file(out/'encoded/frames.jsonl')==r['ledger_sha256'],'expanded distinct final identity')
        os.link(out/'encoded/selected.ivf',out/'selected.ivf')
        receipt=dict(status='EXPANDED_DISTINCT360_PASS',scope='pinned BBB360 three explicit lanes',formal_authority=False,frames=360,gpu_sessions=3,source_sha256=SOURCE_SHA,wall_ns=x['wall_ns'],fps=360e9/x['wall_ns'],peak_gpu_bytes=w['peak_bytes'],report_sha256=digest_file(out/'encoded/report.json'),resource_sha256=digest_file(out/'encode.resource.json'),ivf_sha256=r['ivf_sha256'],recon_sha256=r['recon_sha256'])
        exclusive_json(out/'comparison.json',receipt);print(json.dumps(receipt,sort_keys=True),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=('service','worker','lane','inspect'))
    p.add_argument('--manifest',type=Path,required=True);p.add_argument('--baseline',type=Path);p.add_argument('--out',type=Path);p.add_argument('--witness',type=Path);p.add_argument('--parent',type=int);p.add_argument('--cpu',type=int)
    a=p.parse_args()
    if a.mode=='inspect':
        c,inventory=preflight(a.manifest);print(json.dumps(dict(inventory=inventory,plan=PLAN,binding=binding(c,PLAN),formal_authority=False),sort_keys=True))
    elif a.mode=='service':service(a.manifest.resolve(),a.baseline.resolve(),a.out.resolve(),a.witness)
    elif a.mode=='worker':orchestrate(a.manifest,a.baseline,a.out,a.parent)
    else:lane(a.manifest,a.out,a.cpu,a.parent)
