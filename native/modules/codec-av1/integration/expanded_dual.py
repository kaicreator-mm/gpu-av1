"""Bounded replicated-GOP240 diagnostic; one outer lease, two isolated sessions.

This is a controlled same-workload concurrency experiment, not admission of
arbitrary sources or a new general placement optimizer.
"""
import argparse,ctypes,fcntl,json,os,signal,struct,subprocess,sys,time
from hashlib import sha256
from pathlib import Path
from schedule_portfolio import need,digest
from stream_output import StreamOutput,digest_file
from wide_pipeline import exclusive_json,validate_plan
from wide_gop import FRAME,WIDTH,HEIGHT,FPS
from expanded_executor import preflight,run_lane,verify_receipt
from expanded_compare import read_completed

MANIFEST='113672a25aad6ad61e092be61f8b4dfea1a41fee1685493e2651f05482230b74'
BASE_REPORT='c8eb1d8cf41a15eaad1a33d1be26a9786b1bc6528a687e3a56f404e9bdfb937b'
BASE_IVF='2f17ceb0d76a84485c7d4eb7a8a99551640d8836b34364905cbf110f9be277b7'
BASE_RECON='d8e4e7bf03fe051ade9718dab192d14050d2228189dd2b0094bd3c7a71e08f2d'
PLAN=dict(lanes=[dict(cpu=i,route='rolling-motion') for i in (0,1)],placements=[0,1])

def config(path):
    from gpu_av1_cli import read_config
    c=read_config(path,MANIFEST)
    need(c['frames']==120 and 'validator' in c['expanded'] and 'cost_bridge' in c['expanded'],'expanded dual pinned candidate')
    preflight(c);validate_plan(PLAN,240,{0,1},gop=120,gpu_sessions=2)
    return c

def read_exact(path,pin):
    r,rows,total=read_completed(path,pin)
    need(r['frames']==120 and r['ivf_sha256']==BASE_IVF and r['recon_sha256']==BASE_RECON and total==420191,'expanded dual same workload')
    return r,rows

def exact_rows(a,b):
    need(len(a)==len(b)==120 and all((x['index'],x['key'],x['bits'],x['packet_sha256'],x['recon_sha256'])==(y['index'],y['key'],y['bits'],y['packet_sha256'],y['recon_sha256']) for x,y in zip(a,b)),'expanded dual per-frame drift')

def inherited_lease():
    from panel_host import SHARED,PROJECT
    for p in (SHARED,PROJECT):
        with p.open('r+') as f:
            try:fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:pass
            else:raise ValueError('expanded dual parent lease missing')

def bind_parent(parent):
    need(type(parent) is int and parent>1 and ctypes.CDLL(None,use_errno=True).prctl(1,signal.SIGKILL,0,0,0)==0 and os.getppid()==parent,'expanded dual parent identity')

def lane(path,root,cpu,parent):
    bind_parent(parent);inherited_lease()
    need(os.sched_getaffinity(0)=={0,1} and cpu in (0,1),'expanded dual lane envelope')
    c=config(path);need(os.environ.get('R5_D01_EXPANDED_DUAL')==digest(c),'expanded dual binding')
    os.sched_setaffinity(0,{cpu})
    start=time.monotonic_ns();r=run_lane(c,root/'encoded',context=dict(cli_manifest_id=digest(c)),lane_cpu=cpu,parallel=True)
    end=time.monotonic_ns()
    need(r['ivf_sha256']==BASE_IVF and r['recon_sha256']==BASE_RECON,'expanded dual lane output drift')
    exclusive_json(root/'result.json',dict(cpu=cpu,parent=parent,start_ns=start,end_ns=end,manifest_id=digest(c),report_sha256=digest_file(root/'encoded'/'report.json')))

def merge(sink,encoded,rows,ffmpeg,offset,timing):
    # Decode validated worker output one frame at a time; no unbounded recon
    # buffers and no second encode. Verify every actual decoded pixel hash.
    cmd=[str(ffmpeg),'-nostdin','-v','error','-xerror','-threads','1','-c:v','libdav1d','-i',str(encoded/'selected.ivf'),'-map','0:v:0','-an','-pix_fmt','yuv420p','-fps_mode','passthrough','-f','rawvideo','-']
    with (encoded/'selected.ivf').open('rb') as f,subprocess.Popen(cmd,stdout=subprocess.PIPE) as p:
        try:
            need(f.read(32)==struct.pack('<4sHH4sHHIIII',b'DKIF',0,32,b'AV01',WIDTH,HEIGHT,FPS,1,120,0),'expanded dual IVF header')
            for i,row in enumerate(rows):
                size,pts=struct.unpack('<IQ',f.read(12));packet=f.read(size);shown=p.stdout.read(FRAME)
                need(pts==i and 0<size<=50000 and len(packet)==size and len(shown)==FRAME and sha256(packet).hexdigest()==row['packet_sha256'] and sha256(shown).hexdigest()==row['recon_sha256'],'expanded dual ordered frame proof')
                w=row['evidence'];slots=w['slots'];related=w['timing']['related_bytes']
                need(len(slots)==8 and all(type(v) is int and 0<=v<=i for v in slots) and (i!=0 or slots==[0]*8) and 128<related<=size,'expanded dual slot/timing lineage')
                proof=timing.admit(offset+i,packet,related);timing.commit(offset+i,[offset+v for v in slots])
                sink.append_committed(offset+i,packet,shown,i==0,evidence=dict(gop=offset//120,local_index=i,worker_frame=w,global_timing=proof))
            need(f.read(1)==p.stdout.read(1)==b'' and p.wait(timeout=60)==0,'expanded dual decode EOF')
        finally:
            if p.poll() is None:p.kill();p.wait()

def orchestrate(path,base,out,parent):
    bind_parent(parent);inherited_lease()
    from panel_host import cgroup,check_limits,stable_limits,gpu_idle
    from wide_persistent import Timing
    from wide_pair import pin_files
    c=config(path);before=cgroup();check_limits(before,cpus=(0,1))
    need(os.environ.get('R5_D01_EXPANDED_DUAL')==digest(c),'expanded dual owner binding')
    _,reference=read_exact(base,BASE_REPORT);gpu_idle()
    paths=pin_files(c['assets']);sink=StreamOutput(out,width=WIDTH,height=HEIGHT,fps=FPS,frames=240,packet_cap=50000,context=dict(scope='replicated exact120 twice',formal_authority=False,gpu_sessions=2,gop=120,qindex=8,plan=PLAN,plan_id=digest(PLAN),cli_manifest_id=digest(c),source_sha256=c['source_sha256'],baseline_report_sha256=BASE_REPORT))
    children=[];start=time.monotonic_ns();commits=[];timing=Timing()
    try:
        for cpu in (0,1):
            root=out/f'gop-{cpu:05d}';root.mkdir()
            with (root/'worker.log').open('xb') as log:
                p=subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),'lane','--manifest',str(path),'--out',str(root),'--cpu',str(cpu),'--parent',str(os.getpid())],stdout=log,stderr=subprocess.STDOUT,start_new_session=True)
            children.append((p,root,cpu))
        for p,root,cpu in children:
            while True:
                need(all(x.poll() in (None,0) for x,_,_ in children),'expanded dual child failed')
                need(time.monotonic_ns()-start<900_000_000_000,'expanded dual timeout')
                if p.poll()==0:break
                time.sleep(.1)
            receipt=json.loads((root/'result.json').read_text())
            need(receipt['cpu']==cpu and receipt['parent']==os.getpid() and receipt['manifest_id']==digest(c) and start<=receipt['start_ns']<receipt['end_ns'],'expanded dual lane receipt')
            report,rows=read_exact(root/'encoded',receipt['report_sha256']);exact_rows(reference,rows)
            verify_receipt(report,c,dict(lanes=[PLAN['lanes'][cpu]],placements=[0]))
            merge(sink,root/'encoded',rows,paths['ffmpeg'],120*cpu,timing)
            commits.append(dict(receipt,committed_ns=time.monotonic_ns()))
        gpu_idle();stable_limits(before,cgroup(),cpus=(0,1));config(path)
        need(timing.n==240 and max(r['start_ns'] for r in commits)<min(r['end_ns'] for r in commits),'expanded dual actual overlap')
        sink.context.update(execution=commits,peak_inflight_gops=2,wall_ns=time.monotonic_ns()-start,peak_cpb_bits=timing.peak_bits,peak_decoder_pool=timing.peak_pool)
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
    c=config(path)
    need(os.sched_getaffinity(0)=={0,1} and os.environ.get('R5_D01_EXPANDED_DUAL')==digest(c),'expanded dual service admission')
    need(not out.exists(),'expanded dual fresh output')
    out.mkdir(mode=0o700)
    host=PanelHost(load_witness(witness),timeout=900,diagnostic_cpus=(0,1),scoped_long_frames=240,gpu_budget=(2,2<<30))
    with host.lease():
        host.admit(dict(cli_manifest_id=digest(c),scope='expanded replicated GOP240'))
        with (out/'encode.log').open('xb') as log:
            host.invoke([sys.executable,'-B',str(Path(__file__).resolve()),'worker','--manifest',str(path),'--baseline',str(base),'--out',str(out/'encoded'),'--parent',str(os.getpid())],log)
        r=json.loads((out/'encoded/report.json').read_text());z=json.loads((out/'encode.resource.json').read_text());w=z['gpu_window']
        need(r['frames']==240 and r['keys']==[0,120] and r['dual_decoder_exact'] is True and r['product_qualified'] is False and r['context']['plan_id']==digest(PLAN) and r['context']['cli_manifest_id']==digest(c),'expanded dual final stream')
        need(z['status']=='SCOPED_RESOURCE_PASS' and z['exit_code']==0 and z['step']['cli_manifest_id']==digest(c) and w['peak_processes']==2 and 0<w['peak_bytes']<=2<<30,'expanded dual final resource')
        need(digest_file(out/'encoded/selected.ivf')==r['ivf_sha256'] and digest_file(out/'encoded/frames.jsonl')==r['ledger_sha256'],'expanded dual final identity')
        os.link(out/'encoded/selected.ivf',out/'selected.ivf')
        receipt=dict(status='EXPANDED_DUAL_EXACT_PASS',scope='replicated identical GOP workload only',formal_authority=False,frames=240,gpu_sessions=2,wall_ns=r['context']['wall_ns'],fps=240e9/r['context']['wall_ns'],peak_gpu_bytes=w['peak_bytes'],report_sha256=digest_file(out/'encoded/report.json'),resource_sha256=digest_file(out/'encode.resource.json'),ivf_sha256=r['ivf_sha256'],recon_sha256=r['recon_sha256'])
        exclusive_json(out/'comparison.json',receipt);print(json.dumps(receipt,sort_keys=True),flush=True)

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('mode',choices=('service','worker','lane'))
    p.add_argument('--manifest',type=Path,required=True);p.add_argument('--baseline',type=Path);p.add_argument('--out',type=Path,required=True);p.add_argument('--witness',type=Path);p.add_argument('--parent',type=int);p.add_argument('--cpu',type=int)
    a=p.parse_args()
    if a.mode=='service':service(a.manifest.resolve(),a.baseline.resolve(),a.out.resolve(),a.witness)
    elif a.mode=='worker':orchestrate(a.manifest,a.baseline,a.out,a.parent)
    else:lane(a.manifest,a.out,a.cpu,a.parent)
