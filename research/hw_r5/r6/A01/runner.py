"""A01 bounded single-service runner. No dispatch without controller-pinned plan.
The caller must use a dedicated systemd service and the existing PanelHost leases.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path
from measurement import Ledger, SOURCES, RECOVERY_ORDER, digest, require, sha
from collect import collect, file_sha
from quality_tail import parse_frame_psnr

ROOT=Path('/home/cc/build/hw-r5-r6/a01-physical-g1')
SOURCE_TREE=Path('/home/cc/build/hw-r5-r6/a01-runtime-g1/source')
RUNTIME_PINS=SOURCE_TREE.parent/'runtime-pins.json'
MODULE_DIRS=('native/modules/codec-av1/integration','native/modules/codec-av1/semantic/long_gop','research/g06i','research/g06f/f01','research/g06g/native','research/g06b')
CLI=SOURCE_TREE/'native/modules/codec-av1/integration/gpu_av1_cli.py'
WITNESS=SOURCE_TREE/'research/hw_r5/r5/B00/host_resource_gate.py'
PREP=Path('/home/cc/build/hw-r5-r6/a01-runtime-g1/current-manifests')
PINS={
 'BBB360':{'A':'bf9aeb999da16c8ad62446cd979ff3b0593b05601c35ed892f7a18b9a8e4bcff','B':'1db4f281678aaff840001307421c8b5e2d180d2de04ab8c7ecc95c61f146cfac'},
 'Bigora':{'A':'15a654720f672684e3ba1aa160340779ad652964f502997fca115f0dc5e4c9f3','B':'c92a4235c7503d67b44d2749bc778cb93d9c7ba09e7ecfb8a7723249e2de43ea'},
}

def git_blob(p):
    b=p.read_bytes()
    return hashlib.sha1(('blob %d'%len(b)).encode()+b'\0'+b).hexdigest()

def json_exclusive(p,obj):
    with p.open('x') as f:
        json.dump(obj,f,sort_keys=True,allow_nan=False);f.write('\n');f.flush();os.fsync(f.fileno())

def counters(text):
    result={}
    for line in text.splitlines():
        k,v=line.split()
        require(k not in result and int(v)>=0,'cpu counter domain')
        result[k]=int(v)
    require('usage_usec' in result,'missing cpu usage')
    return result

def pressure(text):
    result={}
    for line in text.splitlines():
        kind,*fields=line.split()
        totals=[int(v[6:]) for v in fields if v.startswith('total=')]
        require(len(totals)==1 and totals[0]>=0 and kind not in result,'pressure total')
        result[kind]=totals[0]
    require('some' in result,'pressure some')
    return result

def sample_extension(base,path,budget):
    # Called under existing PanelHost lease and cancellation-aware monitor.
    r=base(path,budget)
    raw=subprocess.check_output(['nvidia-smi','--query-gpu=utilization.gpu,utilization.memory','--format=csv,noheader,nounits'],text=True,timeout=5)
    gpu,mem=map(int,raw.strip().split(','))
    require(0<=gpu<=100 and 0<=mem<=100,'utilization domain')
    cg=Path('/sys/fs/cgroup')/path.lstrip('/')
    r.update(utilization_gpu=gpu,utilization_memory=mem,
             cpu_stat=counters((cg/'cpu.stat').read_text()),
             pressure={k:pressure((cg/(k+'.pressure')).read_text()) for k in ('cpu','memory','io')},
             sample_end_ns=time.monotonic_ns())
    return r

def summarize(samples,n):
    require(len(samples)>=2,'monitor extent')
    require(all(a['monotonic_ns']<b['monotonic_ns'] and a['sample_end_ns']>=a['monotonic_ns'] and b['sample_end_ns']>=b['monotonic_ns'] for a,b in zip(samples,samples[1:])),'sample clock')
    require(all(a['sample_end_ns']<=b['monotonic_ns'] for a,b in zip(samples,samples[1:])),'overlapping monitor samples')
    active=[r['utilization_gpu'] for r in samples if r['processes']>0]
    require(active,'no active GPU sample')
    dt=samples[-1]['sample_end_ns']-samples[0]['sample_end_ns']
    du=samples[-1]['cpu_stat']['usage_usec']-samples[0]['cpu_stat']['usage_usec']
    require(dt>0 and du>=0,'cpu sample delta')
    psi={}
    for k in ('cpu','memory','io'):
        a,b=samples[0]['pressure'][k],samples[-1]['pressure'][k]
        require(a.keys()==b.keys() and all(b[x]>=a[x] for x in a),'pressure regression')
        psi[k]={x:b[x]-a[x] for x in a}
    return dict(sample_count=len(samples),active_sample_count=len(active),mean_active_gpu_percent=sum(active)/len(active),
                peak_gpu_percent=max(r['utilization_gpu'] for r in samples),cpu_usage_usec_delta=du,cpu_sample_window_ns=dt,
                cpu_admitted_capacity_fraction=du*1000/(dt*n),pressure_total_usec_delta=psi,
                sampled_not_sm_occupancy=True)

def verify_runtime(expected_sha):
    require(sha(expected_sha) and file_sha(RUNTIME_PINS)==expected_sha,'runtime inventory drift')
    pins=json.loads(RUNTIME_PINS.read_text())
    require(pins['module_dirs']==list(MODULE_DIRS) and pins['python']==str(Path(sys.executable).resolve()),'runtime environment')
    require(file_sha(Path(pins['python']))==pins['python_sha256'],'Python executable drift')
    actual={str(f.relative_to(SOURCE_TREE)) for root in MODULE_DIRS for f in (SOURCE_TREE/root).rglob('*') if f.is_file() and (f.suffix in ('.py','.json','.so','.cubin') and '__pycache__' not in f.parts)}
    require(actual==set(pins['files']),'runtime inventory extent drift')
    require(all(file_sha(SOURCE_TREE/k)==v for k,v in pins['files'].items()),'runtime file drift')
    return os.pathsep.join(str(SOURCE_TREE/k) for k in MODULE_DIRS)

def preflight(source,arm):
    require(source in SOURCES and arm in ('A','B'),'source/arm')
    p=PREP/f'{source}-{arm}.json'
    require(file_sha(p)==PINS[source][arm],'manifest pin')
    m=json.loads(p.read_text())
    require(git_blob(CLI)=='a90ab69bb404c08ba83ec9597c65ecec1af05cb2' and git_blob(WITNESS)=='47ce952db73c85349b50335b59175fb93c2b3144','current CLI/witness')
    raw=Path(m['source'])
    require(raw.stat().st_size==1119744000 and file_sha(raw)==SOURCES[source],'raw source drift')
    pins=[*m['assets'].values(),m['cost_pin'],m['entropy_pin'],m['placement']['planner'],m['placement']['costs']]
    require(all(file_sha(Path(x['path']))==x['sha256'] for x in pins),'asset drift')
    return p,m

def quality(m,output,run):
    # External decoder/quality tool only; never encoder or production dependency.
    ff=Path(m['assets']['ffmpeg']['path'])
    require(file_sha(ff)==m['assets']['ffmpeg']['sha256'],'quality tool drift')
    stats=run/'psnr.log'; log=run/'quality.stderr'
    require(not stats.exists() and not log.exists(),'fresh quality receipt')
    cmd=[str(ff),'-nostdin','-v','info','-xerror','-threads','1','-c:v','libdav1d','-i',str(output),
         '-f','rawvideo','-pixel_format','yuv420p','-video_size','1920x1080','-framerate','30','-i',m['source'],
         '-filter_complex_threads','1','-filter_complex',f'[0:v][1:v]psnr=stats_file={stats}', '-an','-f','null','-']
    with log.open('xb') as err:
        subprocess.run(cmd,stdout=subprocess.DEVNULL,stderr=err,check=True,timeout=300)
    rows=stats.read_text().splitlines()
    frame_y=parse_frame_psnr(rows)
    values=re.findall(r'PSNR y:([0-9.]+) u:',log.read_text())
    require(len(values)==1,'quality summary')
    require(file_sha(Path(m['source']))==m['source_sha256'],'post-quality source drift')
    return dict(y_psnr=float(values[0]),frame_y_psnr=frame_y,quality_log_sha256=file_sha(log),quality_frames_sha256=file_sha(stats))

ORIGINAL_ADMISSION='c620942ffae1bdb46df01a04deb2119394edccc22890cbca8f79f82cd617d46c'
FAILURE_PINS={'BBB360-02-A/failure.json':'e9ee22f0be489b3a6a4f2542a2586fc17ba2fc3fa45c4e7cb602fc4264e391df','BBB360-02-A/.gpu-av1-stage-lsufu0qg/encode.resource.json':'61da9dcc9fcb14a387a6f33de2e9fdd035a98a9bc54939960e353cebfc005277','BBB360-02-A/encoded.ivf':'f171d995ff0bad1435811f382b1c014a23541645748d6e1ba8e386c6b0ecc3ff'}

def diagnostic_swap(resource,receipt):
    w=resource['window']; after=resource['after'];before=resource['before']
    require(resource['status']=='SCOPED_RESOURCE_PASS' and resource['exit_code']==0 and not resource['monitor_errors'],'resource witness')
    require(w['swap_out_pages']==0 and 0<=w['swap_in_pages']<=4 and w['min_available_bytes']>=8*(1<<30),'diagnostic global paging bound')
    require(all(x['swap_current']==x['swap_max']==0 and all(x['events'][k]==0 for k in ('max','oom','oom_kill')) for x in (before,after)),'service resource bound')
    require(receipt['host_swap_in_pages']==w['swap_in_pages'] and receipt['host_swap_out_pages']==0,'paging counter identity')
    return 'GLOBAL_SWAPIN_DESCRIPTIVE_ONLY' if w['swap_in_pages'] else 'ZERO_GLOBAL_PAGING'

def run_once(source,arm,admission_sha):
    require(sha(admission_sha),'admission SHA')
    # Controller creates this exact plan once; no default or generated authority.
    ap=ROOT/'CONTINUATION_PLAN.json'
    require(file_sha(ap)==admission_sha,'controller plan drift')
    a=json.loads(ap.read_text())
    require(a['status']=='CONTROLLER_CONTINUATION_ADMITTED' and a['manifests']==PINS and a['ledger']==str(ROOT/'attempts.sqlite') and a['dispatch']=='R6-A01-builder-1388f22-g1','admitted plan identity')
    require(a['runner_sha256']==file_sha(Path(__file__).resolve()) and a['collector_sha256']==file_sha(Path(__file__).with_name('collect.py')) and a['measurement_sha256']==file_sha(Path(__file__).with_name('measurement.py')),'runner code drift')
    require(a['original_admission_sha256']==ORIGINAL_ADMISSION and file_sha(ROOT/'ADMITTED_PLAN.json')==ORIGINAL_ADMISSION,'original admission drift')
    require(a['retained_failure_pins']==FAILURE_PINS and all(file_sha(ROOT/k)==v for k,v in FAILURE_PINS.items()),'failure evidence drift')
    require(a['order']=={k:list(v) for k,v in RECOVERY_ORDER.items()} and a['max_total']==16 and a['max_per_source']==8 and a['global_swapin_max_pages']==4,'continuation scope')
    runtime_path=verify_runtime(a['runtime_pins_sha256'])
    require(all(a[k+'_sha256']==file_sha(Path(__file__).with_name(k+'.py')) for k in ('frame_trace','device_timing','quality_tail')),'trace analyzer drift')
    p,m=preflight(source,arm)
    n=2 if arm=='A' else 3
    require(os.sched_getaffinity(0)==set(range(n)),'CPU affinity')
    os.environ['PYTHONPATH']=runtime_path
    sys.path[:0]=runtime_path.split(os.pathsep)
    os.environ['R6_A01_TRACE']='1'
    os.environ['R5_D01_HOST_PROFILE']='0'
    os.environ['GPU_AV1_PROFILE_STAGES']='1'
    import panel_host
    import gpu_av1_cli
    panel_host.check_limits(panel_host.cgroup(),cpus=tuple(range(n)))
    panel_host.gpu_idle()
    # Existing locks are still acquired by the original CLI; a race after
    # reservation is a consumed failed attempt, never retried.
    ledger=Ledger(ROOT/'attempts.sqlite',PINS)
    with ledger.tx():
        ledger.db.execute('CREATE TABLE IF NOT EXISTS admission (id INTEGER PRIMARY KEY CHECK(id=1), pin TEXT NOT NULL)')
        require(ledger.db.execute('SELECT pin FROM admission').fetchone()==(ORIGINAL_ADMISSION,),'original ledger admission drift')
        ledger.db.execute('CREATE TABLE IF NOT EXISTS continuation (id INTEGER PRIMARY KEY CHECK(id=1), pin TEXT NOT NULL)')
        ledger.db.execute('INSERT OR IGNORE INTO continuation VALUES(1,?)',(admission_sha,))
        require(ledger.db.execute('SELECT pin FROM continuation').fetchone()==(admission_sha,),'continuation pin drift')
    ordinal=ledger.reserve(source,arm,PINS[source][arm],recovery=True)
    run=ROOT/f'{source}-{ordinal:02d}-{arm}'
    try:
        run.mkdir(mode=0o700)
        os.environ['R5_D01_SCOPED_MANIFEST_SHA256']=PINS[source][arm]
        os.environ['R5_D01_DIAGNOSTIC_CPUS']=','.join(str(i) for i in range(n))
        os.environ['OMP_NUM_THREADS']='1'
        original=panel_host.gpu_sample
        panel_host.gpu_sample=lambda path,budget:sample_extension(original,path,budget)
        output=run/'encoded.ivf'
        try:
            start=time.monotonic_ns()
            result=gpu_av1_cli.scoped_service(p,PINS[source][arm],output,WITNESS,input_path=Path(m['source']))
            wall=time.monotonic_ns()-start
        finally:panel_host.gpu_sample=original
        stage=Path(result['receipt']).parent.parent
        require(stage.parent==run and result['status']=='SCOPED_CLI_COMPLETE','service result identity')
        receipt=collect(stage,p,source,arm,PINS[source][arm],require_trace=True)
        require(file_sha(output)==receipt['ivf_sha256'],'published output identity')
        resource=json.loads((stage/'encode.resource.json').read_text())
        receipt['diagnostic_paging_disposition']=diagnostic_swap(resource,receipt)
        receipt.update(service_ns=wall,telemetry=summarize(resource['gpu_window']['samples'],n),
                       dual_decode_exact=True,resource_pass=True,released=True,**quality(m,output,run))
        require(wall>=receipt['encode_merge_ns'],'service timing')
        for key in ('service_ns','y_psnr','cpu_utilization','gpu_utilization'):
            receipt['unknown'].pop(key,None)
        receipt['runtime_pins_sha256']=a['runtime_pins_sha256']
        receipt['status']='SCOPED_A01_INVOCATION_RECEIPT'
        json_exclusive(run/'receipt.json',receipt)
        ledger.finish(source,ordinal,'PASS',digest(receipt))
        return receipt
    except BaseException as exc:
        if run.is_dir() and not (run/'failure.json').exists():
            json_exclusive(run/'failure.json',dict(status='HOLD',error=str(exc)))
        ledger.finish(source,ordinal,'FAIL')
        raise
    finally:ledger.close()

if __name__=='__main__':
    p=argparse.ArgumentParser()
    p.add_argument('mode',choices=('preflight','run'))
    p.add_argument('source',choices=SOURCES);p.add_argument('arm',choices=('A','B'));p.add_argument('--admission-sha256')
    a=p.parse_args()
    if a.mode=='preflight':
        path,m=preflight(a.source,a.arm);print(json.dumps(dict(status='PREFLIGHT_ONLY',manifest=str(path),sha256=file_sha(path),formal_authority=False)))
    else:print(json.dumps(run_once(a.source,a.arm,a.admission_sha256),sort_keys=True,allow_nan=False))
