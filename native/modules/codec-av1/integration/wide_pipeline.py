"""Bounded full-stream GOP executor for explicit externally supplied placement.

Independent closed GOPs, each with its own native reference owner. This is an
execution adapter, not a placement optimizer. One GPU lane by default; explicit bounded dual diagnostic only. CPU lanes
are disjoint. Existing task/service admission is mandatory outside this file.
"""
import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path
from schedule_portfolio import digest, identity, need
from stream_output import StreamOutput, digest_file
from wide_gop import FRAME, WIDTH, HEIGHT, FPS, packets
from wide_pair import pin_files
from wide_quantizer import supported, check_scope

ROUTES = ('rolling-cpu', 'rolling-sm70', 'rolling-frontier', 'rolling-motion')
MAX_LANES = 4
MAX_RECORD = 64*1024*1024
MAX_IVF = 32+4*(12+16*1024*1024)


def stream_groups(frames):
    need(type(frames) is int and 8 <= frames <= 36000, 'full stream frame bound')
    q,r=divmod(frames,4)
    return [4]*(q-1)+[3,2] if r==1 else [4]*q+([r] if r else [])


def long_groups(frames,*,long_window=False):
    need(type(long_window) is bool and type(frames) is int and (frames in (720,1080) if long_window else 8<=frames<=120 or frames in (240,360)),'fixed GOP extent')
    return [120]*(frames//120)+([frames%120] if frames%120 else [])

def validate_plan(plan, frames, affinity, *, gop=None,gpu_sessions=1,long_window=False):
    need(type(plan) is dict and set(plan)=={'lanes','placements'}, 'explicit placement plan')
    need(gop is None or type(gop) is int and gop==120,'explicit GOP mode')
    need(type(long_window) is bool and (not long_window or gop==120 and gpu_sessions in (2,3)),'long window scope')
    sizes=stream_groups(frames) if gop is None else long_groups(frames,long_window=long_window);lanes=plan['lanes'];places=plan['placements']
    need(type(lanes) is list and 1<=len(lanes)<=MAX_LANES,'lane bound')
    need(type(places) is list and len(places)==len(sizes),'placement extent')
    cpus=set();gpu=0
    for lane in lanes:
        need(type(lane) is dict and set(lane)=={'cpu','route'},'lane shape')
        cpu,route=lane['cpu'],lane['route']
        need(type(cpu) is int and cpu in affinity and cpu not in cpus and route in ROUTES,'lane resource identity')
        cpus.add(cpu);gpu+=route!='rolling-cpu'
    need(type(gpu_sessions) is int and gpu_sessions in (1,2,3) and gpu<=gpu_sessions,'single GPU lane')
    if gpu_sessions==2:
        need(gop==120 and (long_window or frames in (240,360)) and len(lanes)==gpu==2 and all(l['route']=='rolling-motion' for l in lanes),'dual GPU plan scope')
    if gpu_sessions==3:need(gop==120 and (long_window or frames==360) and len(lanes)==gpu==3 and all(l['route']=='rolling-motion' for l in lanes),'triple GPU plan scope')
    if gop is not None:need(all(l['route']!='rolling-frontier' for l in lanes),'persistent route')
    need(all(type(p) is int and 0<=p<len(lanes) for p in places) and set(places)==set(range(len(lanes))),'placement identity')
    if long_window:
        need(all(set(places[i:i+3])==set(range(len(lanes))) for i in range(0,len(places),3)),'long window lane coverage')
    return sizes


def validate_long_binding(plan,frames,source_sha256,context,gpu_sessions):
    receipt=context.get('r7_long_window')
    need(type(receipt) is dict and set(receipt)=={'frames','source_sha256','plan_id','gpu_sessions','windows','formal_authority'} and receipt['frames']==frames and receipt['source_sha256']==source_sha256 and receipt['plan_id']==digest(plan) and receipt['gpu_sessions']==gpu_sessions and receipt['formal_authority'] is False,'long window binding')
    windows=receipt['windows'];need(type(windows) is list and len(windows)==frames//360,'long window extent')
    for i,w in enumerate(windows):
        part=dict(lanes=plan['lanes'],placements=plan['placements'][3*i:3*i+3])
        need(type(w) is dict and set(w)=={'first_frame','first_gop','frames','plan_id'} and w==dict(first_frame=i*360,first_gop=i*3,frames=360,plan_id=digest(part)),'long window lineage')
    return receipt


def validate_strategy(plan, graph_pins=None, filter_pin=None, gpu_filters=False):
    """One coding strategy across lanes; residency is physical placement only."""
    need(type(gpu_filters) is bool, 'explicit GPU filter selection')
    routes={lane['route'] for lane in plan['lanes']}
    gpu=bool(routes-{'rolling-cpu'})
    need(not (graph_pins is not None or filter_pin is not None) or not routes.intersection({'rolling-frontier','rolling-motion'}),
         'frontier graph/filter combination not admitted')
    need(not gpu_filters or gpu and filter_pin is not None,'GPU filter strategy')
    if graph_pins is not None:
        base={'rank','graph','bridge','entropy'}
        need(type(graph_pins) is dict and set(graph_pins) in (base,base|{'resident','resident_cubin'}),'wide graph pins')
        need('resident' not in graph_pins or gpu,'resident strategy requires GPU lane')
        for pin in graph_pins.values():check_pin(pin)
    if filter_pin is not None:check_pin(filter_pin)
    return dict(graph_pins=graph_pins,filter_pin=filter_pin,gpu_filters=gpu_filters)


def check_pin(pin):
    need(type(pin) is dict and set(pin)=={'path','sha256'} and identity(pin['sha256'],64),'strategy asset pin')
    path=Path(pin['path'])
    need(path.is_absolute() and path.resolve()==path and path.is_file() and digest_file(path)==pin['sha256'],'strategy asset drift')


def lane_strategy(strategy,route):
    gpu=route!='rolling-cpu';graph=strategy['graph_pins']
    if graph is not None and not gpu:
        graph={k:v for k,v in graph.items() if k not in ('resident','resident_cubin')}
    return dict(graph_pins=graph,filter_pin=strategy['filter_pin'],gpu_filters=gpu and strategy['gpu_filters'])


def verify_strategy(rows,metrics,options):
    graph=options['graph_pins'];filtered=options['filter_pin'] is not None
    if graph is not None:
        from wide_region_graph import verify_graph_frames
        summary=verify_graph_frames(rows)
        need(metrics.get('wide_graph')==summary,'GOP graph receipt')
        resident=metrics.get('wide_resident')
        if 'resident' in graph:
            need(type(resident) is dict and resident['frames']==summary['inter_frames'],'GOP resident coverage')
            need(all(row['wide_graph']['projection']['projection_device'] is not None for row in rows if not row['key']),'GOP resident proof')
        else:need(resident is None and all(row['wide_graph']['projection']['projection_device'] is None for row in rows if not row['key']),'unexpected GOP residency')
    else:need('wide_graph' not in metrics and 'wide_resident' not in metrics,'unexpected GOP graph')
    if filtered:
        from wide_filters import verify_filter_frames
        summary=verify_filter_frames(rows)
        provider='native-sm70-visible' if options['gpu_filters'] else 'native-cpu-visible'
        need(metrics.get('wide_filter')==summary and summary['provider']==provider,'GOP filter receipt')
        if options['gpu_filters']:
            from wide_gpu_filters import verify_device
            need(metrics.get('wide_gpu_filter')==verify_device(metrics['device'],len(rows)),'GOP GPU filter receipt')
        else:need('wide_gpu_filter' not in metrics,'unexpected GPU filter')
    else:need('wide_filter' not in metrics and 'wide_gpu_filter' not in metrics,'unexpected GOP filter')

def exclusive_json(path,obj):
    with path.open('x') as f:
        json.dump(obj,f,sort_keys=True,allow_nan=False);f.flush();os.fsync(f.fileno())


def worker(job_path):
    """Child only; never acquires its own lease or publishes final output."""
    root=job_path.parent;job=json.loads(job_path.read_text());lane=job['lane'];n=job['frames']
    persistent=job.get('fixed_gop')==120
    need(type(n) is int and (8<=n<=120 if persistent else 2<=n<=4) and lane['route'] in ROUTES,'worker scope')
    available=os.sched_getaffinity(0)
    need(lane['cpu'] in available,'GOP worker outside admitted affinity')
    diagnostic=os.environ.get('R5_D01_DIAGNOSTIC_CPUS')
    if lane['cpu']!=0:
        need(diagnostic==','.join(map(str,sorted(available))) and 1<=len(available)<=4,'GOP diagnostic lane admission')
    os.sched_setaffinity(0,{lane['cpu']})
    need(os.environ.get('OMP_NUM_THREADS')=='1' and not any(v!='0' for k,v in os.environ.items() if k.startswith('GPU_AV1_EXPERIMENTAL_')),'worker environment')
    paths=pin_files(job['assets'])
    if persistent:
        from ctypes import CDLL
        # Bind the detached long worker to its actual owning process.
        # The service cgroup remains the outer teardown boundary.
        need(CDLL(None,use_errno=True).prctl(1,signal.SIGKILL,0,0,0)==0 and os.getppid()==job['parent_pid'],'persistent parent lifetime')
        from wide_persistent import run as persistent_run
        src=root/'source.yuv';need(src.stat().st_size==n*FRAME and digest_file(src)==job['source_sha256'],'persistent worker source pin')
        t=time.monotonic_ns()
        with src.open('rb') as f:
            report=persistent_run(f,root/'encoded',frames=n,assets=job['assets'],context_info=dict(job_id=digest(job)),expected_source_sha256=job['source_sha256'],qindex=job['qindex'],route=lane['route'],batch_score=job.get('batch_score',False),entropy_pin=job.get('entropy_pin'),coeff_pin=job.get('coeff_pin'),cost_pin=job.get('cost_pin'),resident_score=job.get('resident_score',False),shared_source=job.get('shared_source',False),compact_prediction=job.get('compact_prediction',False),byte_pixels=job.get('byte_pixels',False),cpu_projection=job.get('cpu_projection','reference'),motion_trials=job.get('motion_trials',False),anchor_reuse=job.get('anchor_reuse',False),leaf_reuse=job.get('leaf_reuse',False),motion_dedup=job.get('motion_dedup',False),leaf_metadata=job.get('leaf_metadata',False),stream_ordered_io=job.get('stream_ordered_io',False),key_rd_scale=job.get('key_rd_scale',1),inter_rd_scale=job.get('inter_rd_scale',1),recon_path=root/'recon.yuv',lane_cpu=lane['cpu'] if lane['cpu']!=0 else None)
        end=time.monotonic_ns()
        need(digest_file(root/'recon.yuv')==report['recon_sha256'],'persistent worker reconstruction pin')
        exclusive_json(root/'result.json',dict(job_id=digest(job),report_sha256=digest_file(root/'encoded'/'report.json'),start_ns=t,end_ns=end))
        return
    raw=(root/'source.yuv').read_bytes()
    need(len(raw)==n*FRAME and hashlib.sha256(raw).hexdigest()==job['source_sha256'],'worker source identity')
    from wide_rolling import native_rolling_encoder
    gpu=lane['route']!='rolling-cpu';frontier=lane['route']=='rolling-frontier'
    if not gpu:os.environ['CUDA_VISIBLE_DEVICES']=''
    if frontier:os.environ['GPU_AV1_EXPERIMENTAL_FRONTIER']='1'
    strategy=job['strategy'];options=lane_strategy(strategy,lane['route'])
    qindex=job.get('qindex',208);need(supported(qindex),'worker qindex scope')
    encoder,_=native_rolling_encoder(paths['native'],paths['cubin'].read_bytes() if gpu else None,frontier=frontier,qindex=qindex,**options,**({'lane_cpu':lane['cpu']} if lane['cpu']!=0 else {}),**({'motion':True} if lane['route']=='rolling-motion' else {}))
    t=time.monotonic_ns();ivf,recon,ledger,metrics=encoder(raw,n);end=time.monotonic_ns()
    need(len(ivf)<=MAX_IVF and len(recon)==n*FRAME,'worker result extent')
    for name,data in (('result.ivf',ivf),('recon.yuv',recon)):
        with (root/name).open('xb') as f:f.write(data)
    pin_files(job['assets'])
    exclusive_json(root/'result.json',dict(job_id=digest(job),ivf_sha256=digest_file(root/'result.ivf'),recon_sha256=digest_file(root/'recon.yuv'),ledger=ledger,metrics=metrics,start_ns=t,end_ns=end))


def collect(root,job):
    p=root/'result.json';need(0<p.stat().st_size<=MAX_RECORD,'worker receipt bound')
    r=json.loads(p.read_text());need(r['job_id']==digest(job),'worker job identity')
    n=job['frames'];i,y=root/'result.ivf',root/'recon.yuv'
    need(32<i.stat().st_size<=MAX_IVF and y.stat().st_size==n*FRAME,'worker file extent')
    ivf,recon=i.read_bytes(),y.read_bytes()
    need(hashlib.sha256(ivf).hexdigest()==r['ivf_sha256'] and hashlib.sha256(recon).hexdigest()==r['recon_sha256'],'worker artifact identity')
    need(type(r['start_ns']) is int and type(r['end_ns']) is int and r['end_ns']>r['start_ns'],'worker timing')
    return ivf,recon,r


def completed_worker(root,job):
    """Before early lane reuse, bind successful child receipt and release proof.
    Full spool identity and publication checks remain in ordered consume.
    """
    path=root/'result.json';need(0<path.stat().st_size<=(65536 if job.get('fixed_gop') else MAX_RECORD),'early result extent')
    r=json.loads(path.read_text())
    need(r['job_id']==digest(job) and type(r['start_ns']) is int and type(r['end_ns']) is int and r['end_ns']>r['start_ns'],'early worker identity')
    gpu=job['lane']['route']!='rolling-cpu'
    if job.get('fixed_gop'):
        report=root/'encoded'/'report.json'
        need(0<report.stat().st_size<=MAX_RECORD and digest_file(report)==r['report_sha256'],'early report identity')
        d=json.loads(report.read_text());c=d['context']
        need(d['dual_decoder_exact'] is True and d['product_qualified'] is False and d['frames']==job['frames'] and c['job_id']==digest(job) and c['source_sha256']==job['source_sha256'],'early report binding')
        device=c.get('device')
    else:device=r['metrics']['device']
    need((device is not None and device['context_destroyed'] is True and not device['cleanup_errors']) if gpu else device is None,'early device release')


def run(source,out,*,frames,plan,assets,context,pad,expected_source_sha256,timeout=900,decode_timeout=3600,launch=None,graph_pins=None,filter_pin=None,gpu_filters=False,qindex=208,gop=None,batch_score=False,entropy_pin=None,coeff_pin=None,cost_pin=None,resident_score=False,shared_source=False,compact_prediction=False,byte_pixels=False,cpu_projection="reference",motion_trials=False,anchor_reuse=False,leaf_reuse=False,motion_dedup=False,leaf_metadata=False,gpu_sessions=1,stream_ordered_io=False,key_rd_scale=1,inter_rd_scale=1,completed_window=0,long_window=False,ready_refill=False):
    """Consume a fixed plan with bounded in-flight GOPs, strict in-order commit.

    All child process groups belong to this invocation; failure kills only
    those groups, preserves partial evidence, and never publishes selected.ivf.
    The owner service supplies the resource envelope and exclusive leases.
    launch is a test seam; production uses isolated Python subprocesses.
    """
    need(supported(qindex),'pipeline qindex scope')
    sizes=validate_plan(plan,frames,os.sched_getaffinity(0),gop=gop,gpu_sessions=gpu_sessions,long_window=long_window);lanes=plan['lanes'];places=plan['placements']
    need(type(ready_refill) is bool and (not ready_refill or completed_window==1 and len(lanes)>=2 and len({l['route'] for l in lanes})==1),'ready refill homogeneous lanes')
    if long_window:
        need(completed_window==1,'long window spool credit')
        validate_long_binding(plan,frames,expected_source_sha256,context,gpu_sessions)
    if gpu_sessions>1:need(context.get('input_lineage',{}).get('gop_placement',{}).get('gpu_sessions')==gpu_sessions and batch_score and resident_score and motion_trials and stream_ordered_io,'dual GPU generated candidate scope')
    need(type(timeout) is int and 1<=timeout<=900,'GOP timeout')
    need(type(expected_source_sha256) is str and len(expected_source_sha256)==64,'source pin')
    strategy=validate_strategy(plan,graph_pins,filter_pin,gpu_filters)
    check_scope(qindex,frontier=any(l['route']=='rolling-frontier' for l in lanes),**strategy)
    if gop is not None:need(graph_pins is None and filter_pin is None and not gpu_filters,'persistent plain strategy')
    from key_rd_policy import check_key_rd
    check_key_rd(key_rd_scale,qindex,gop,inter_rd_scale)
    need(key_rd_scale==1 or anchor_reuse and stream_ordered_io and all(l['route']=='rolling-motion' for l in lanes),'pipeline Q8 key RD provider scope')
    need(type(stream_ordered_io) is bool and (not stream_ordered_io or resident_score),'pipeline ordered IO scope')
    need(type(leaf_metadata) is bool and (not leaf_metadata or leaf_reuse and anchor_reuse),'pipeline leaf metadata scope')
    need(type(motion_dedup) is bool and (not motion_dedup or leaf_reuse),'pipeline motion dedup scope')
    need(type(leaf_reuse) is bool and (not leaf_reuse or motion_trials),'pipeline leaf reuse scope')
    need(type(anchor_reuse) is bool and (not anchor_reuse or byte_pixels and gop==120),'pipeline anchor reuse scope')
    need(type(motion_trials) is bool and (not motion_trials or resident_score and byte_pixels),'pipeline motion trials scope')
    need(cpu_projection in ('reference','avx2') and (cpu_projection=='reference' or gop==120),'pipeline CPU projection scope')
    need(type(byte_pixels) is bool and (not byte_pixels or gop==120),'pipeline byte pixels scope')
    need(type(compact_prediction) is bool and (not compact_prediction or shared_source),'pipeline compact prediction scope')
    need(type(shared_source) is bool and (not shared_source or resident_score),'pipeline shared source scope')
    need(type(resident_score) is bool and (not resident_score or batch_score),'pipeline resident score scope')
    need(type(batch_score) is bool and (not batch_score or gop==120 and any(l['route']=='rolling-motion' for l in lanes) and all(l['route'] in ('rolling-motion','rolling-cpu') for l in lanes)),'pipeline batch route')
    if entropy_pin is not None:
        need(gop==120,'native entropy fixed GOP scope');check_pin(entropy_pin)
    if coeff_pin is not None:
        need(gop==120,'native coefficient fixed GOP scope');check_pin(coeff_pin)
    if cost_pin is not None:
        need(gop==120 and coeff_pin is None,'native cost fixed GOP scope');check_pin(cost_pin)
    pin_files(assets);out=Path(out)
    need(type(completed_window) is int and completed_window in (0,1) and (not completed_window or len(lanes)>=2),'completed spool window')
    if completed_window:
        import shutil
        # Private raw/recon spools + bounded receipts/IVF, including the
        # additional completed slot. Keep a separate 1 GiB disk reserve.
        spool_cap=(len(lanes)+1)*(2*max(sizes)*FRAME+MAX_RECORD+32+max(sizes)*(12+16*1024**2 if not gop else 12+50000))
        need(shutil.disk_usage(out.parent).free>=spool_cap+(1<<30),'completed spool disk reserve')
    sink=StreamOutput(out,width=WIDTH,height=HEIGHT,fps=FPS,frames=frames,packet_cap=50000 if gop else 16*1024**2,
        context=dict(context,gpu_sessions=gpu_sessions,gop=gop,batch_score=batch_score,entropy_pin=entropy_pin,coeff_pin=coeff_pin,cost_pin=cost_pin,resident_score=resident_score,shared_source=shared_source,compact_prediction=compact_prediction,byte_pixels=byte_pixels,cpu_projection=cpu_projection,motion_trials=motion_trials,anchor_reuse=anchor_reuse,leaf_reuse=leaf_reuse,motion_dedup=motion_dedup,leaf_metadata=leaf_metadata,stream_ordered_io=stream_ordered_io,key_rd_scale=key_rd_scale,inter_rd_scale=inter_rd_scale,route='wide-rolling-pipeline',qindex=qindex,plan=plan,plan_id=digest(plan),gop_sizes=sizes,strategy=strategy,strategy_id=digest(strategy),scope='independent closed GOP execution; explicit strategy; no restoration'))
    global_timing=None
    if gop:
        from wide_persistent import Timing
        global_timing=Timing()
    work=out/'work';work.mkdir();active={};busy=set();released=set();next_gop=0;first=0;peak=0;peak_spooled=0;early_releases=0;early_refills=0;actual_placements=[];source_hash=hashlib.sha256();commits=[];start=time.monotonic_ns()
    trace=bool(gop) and os.environ.get('R6_A01_TRACE','0')=='1'; clocks={}
    def spawn(job_path,log):
        env=dict(os.environ,PYTHONDONTWRITEBYTECODE='1',OMP_NUM_THREADS='1')
        return subprocess.Popen([sys.executable,'-B',str(Path(__file__).resolve()),'--worker',str(job_path.resolve())],stdout=log,stderr=subprocess.STDOUT,start_new_session=True,env=env)
    launch=launch or spawn
    def fill():
        nonlocal next_gop,peak,first,peak_spooled
        # Input and fixed placement stay sequential. One opt-in completed
        # spool credit does not create an additional running worker credit.
        while next_gop<len(sizes) and len(active)<len(lanes)+completed_window and len(busy)<len(lanes):
            g=next_gop;lane_id=places[g]
            if lane_id in busy:
                if not ready_refill:break
                # Closed GOPs can use any free already-admitted identical route.
                free=[i for i,l in enumerate(lanes) if i not in busy and l['route']==lanes[lane_id]['route']]
                if not free:break
                lane_id=min(free,key=lambda i:(actual_placements.count(i),i))
            if trace: clocks[g]={'input_begin_ns':time.monotonic_ns()}
            n=sizes[g];root=work/f'{g:05d}';root.mkdir();group_hash=hashlib.sha256()
            with (root/'source.yuv').open('xb') as f:
                for _ in range(n if gop else 1):
                    extent=FRAME if gop else n*FRAME
                    raw=source.read(extent);need(type(raw) is bytes and len(raw)==extent,'full stream source extent')
                    source_hash.update(raw);group_hash.update(raw);f.write(raw)
            job=dict(gop=g,first=first,frames=n,lane_id=lane_id,lane=lanes[lane_id],source_sha256=group_hash.hexdigest(),assets=assets,strategy=strategy,qindex=qindex)
            if gop:job.update(fixed_gop=gop,parent_pid=os.getpid(),batch_score=batch_score and job['lane']['route']=='rolling-motion',entropy_pin=entropy_pin,coeff_pin=coeff_pin,cost_pin=cost_pin,resident_score=resident_score and job['lane']['route']=='rolling-motion',shared_source=shared_source and job['lane']['route']=='rolling-motion',compact_prediction=compact_prediction and job['lane']['route']=='rolling-motion',byte_pixels=byte_pixels,cpu_projection=cpu_projection,motion_trials=motion_trials and job['lane']['route']=='rolling-motion',anchor_reuse=anchor_reuse,leaf_reuse=leaf_reuse and job['lane']['route']=='rolling-motion',motion_dedup=motion_dedup and job['lane']['route']=='rolling-motion',leaf_metadata=leaf_metadata and job['lane']['route']=='rolling-motion',stream_ordered_io=stream_ordered_io and job['lane']['route']=='rolling-motion',key_rd_scale=key_rd_scale,inter_rd_scale=inter_rd_scale)
            exclusive_json(root/'job.json',job)
            if trace: clocks[g]['launch_begin_ns']=time.monotonic_ns()
            with (root/'worker.log').open('xb') as log:p=launch(root/'job.json',log)
            if trace: clocks[g]['launch_return_ns']=time.monotonic_ns()
            active[g]=(p,root,job,time.monotonic());busy.add(lane_id);actual_placements.append(lane_id);next_gop+=1;first+=n;peak=max(peak,len(busy));peak_spooled=max(peak_spooled,len(active))
    try:
        fill();index=0
        for g,n in enumerate(sizes):
            need(g in active,'placement progress');p,root,job,began=active[g]
            # Poll every in-flight child, not merely the oldest, so a later
            # failure stops admission immediately. No retry or provider fallback.
            while True:
                for child,_,_,t0 in active.values():
                    rc=child.poll();need(rc is None or rc==0,'GOP worker failed')
                    need(rc is not None or time.monotonic()-t0<timeout,'GOP worker timeout')
                if p.poll()==0:break
                if completed_window:
                    # Successful later children relinquish only execution
                    # credits. Their spools remain owned until ordered commit.
                    for other,(child,child_root,child_job,_) in tuple(active.items()):
                        if other!=g and other not in released and child.poll()==0:
                            completed_worker(child_root,child_job)
                            busy.remove(child_job['lane_id']);released.add(other);early_releases+=1
                    before=next_gop;fill();early_refills+=next_gop-before
                time.sleep(.02)
            if gop:
                from persistent_handoff import consume
                if trace: clocks[g]['consume_begin_ns']=time.monotonic_ns()
                record=consume(root,job,sink,index,timing=global_timing)
                if trace: record['a01_dispatch_clock']=clocks[g]
                commits.append(record);index+=n
                import shutil
                shutil.rmtree(root)
                del active[g]
                if g in released:released.remove(g)
                else:busy.remove(job['lane_id'])
                fill();continue
            ivf,recon,r=collect(root,job);pk=packets(ivf,n);rows=r['ledger']['frames'];need(len(rows)==n,'GOP ledger extent')
            if qindex!=208:
                from wide_quantizer import context as qcontext
                need(r['metrics'].get('quantizer')==dict(qindex=qindex,coeff_context=qcontext(qindex)),'GOP quantizer receipt')
            device=r['metrics']['device'];gpu=job['lane']['route']!='rolling-cpu'
            if gpu:
                need(device is not None and device['context_destroyed'] is True and not device['cleanup_errors'] and device['ac']>0,'GOP GPU evidence')
                if job['lane']['route']=='rolling-frontier':
                    f=r['metrics']['frontier_binding'];need(f['groups']==device['frame_epoch']['admitted_frontier_groups'] and device['frontier_saved_launches']>0,'GOP frontier evidence')
                if job['lane']['route']=='rolling-motion':
                    from wide_rolling import verify_motion
                    need(r['metrics'].get('wide_motion')==verify_motion(device,sum(not row['key'] for row in rows)),'GOP motion proof')
                else:need('wide_motion' not in r['metrics'],'unexpected GOP motion')
            else:need(device is None,'unexpected GOP device')
            options=lane_strategy(strategy,job['lane']['route']);verify_strategy(rows,r['metrics'],options)
            # Retain bounded per-GOP evidence; remove only successful private
            # bulk scratch after output consumption. Journal binds the receipt.
            receipt=out/f'gop-{g:05d}.json'
            summary=[{k:row[k] for k in ('index','key','recon_sha256','rolling')} for row in rows]
            for entry,row in zip(summary,rows,strict=True):
                for k in ('wide_graph','wide_filter'):
                    if k in row:entry[k]=row[k]
            exclusive_json(receipt,dict(job=job,worker_receipt_sha256=digest_file(root/'result.json'),
                ledger_sha256=digest(r['ledger']),frames=summary,metrics=r['metrics'],ivf_sha256=r['ivf_sha256'],
                recon_sha256=r['recon_sha256'],start_ns=r['start_ns'],end_ns=r['end_ns'],
                scope='bounded frame proof; full block ledger digest only'))
            h=digest_file(receipt)
            for j,(packet,row) in enumerate(zip(pk,rows,strict=True)):
                shown=recon[j*FRAME:(j+1)*FRAME]
                need(row['index']==j and type(row['key']) is bool and (j!=0 or row['key']) and row['recon_sha256']==hashlib.sha256(pad(shown)).hexdigest(),'GOP frame proof')
                evidence=dict(gop=g,local_index=j,receipt_sha256=h,rolling=row['rolling'])
                if options['filter_pin'] is not None:
                    need(row['wide_filter']['visible_sha256']==hashlib.sha256(shown).hexdigest(),'GOP filtered publication')
                    evidence['wide_filter']=row['wide_filter']
                sink.append_committed(index,packet,shown,row['key'],evidence=evidence);index+=1
            commits.append(dict(gop=g,lane=job['lane_id'],start_ns=r['start_ns'],end_ns=r['end_ns'],committed_ns=time.monotonic_ns(),receipt_sha256=h))
            for name in ('source.yuv','result.ivf','recon.yuv','result.json','job.json','worker.log'):(root/name).unlink()
            root.rmdir();del active[g]
            if g in released:released.remove(g)
            else:busy.remove(job['lane_id'])
            fill()
        need(index==frames and not active and not busy and not released and next_gop==len(sizes),'full stream completion')
        need(source.read(1)==b'' and source_hash.hexdigest()==expected_source_sha256,'full stream source pin/EOF')
        pin_files(assets);need(validate_strategy(plan,graph_pins,filter_pin,gpu_filters)==strategy,'strategy drift');work.rmdir()
        sink.context.update(source_sha256=source_hash.hexdigest(),peak_inflight_gops=peak,wall_ns=time.monotonic_ns()-start,execution=commits)
        if ready_refill:
            need(len(actual_placements)==len(places) and all(lanes[a]['route']==lanes[b]['route'] for a,b in zip(actual_placements,places,strict=True)),'actual lane lineage')
            sink.context.update(ready_refill=dict(policy='same-route free admitted lane',planned=list(places),actual=actual_placements,
                reassigned=sum(a!=b for a,b in zip(actual_placements,places,strict=True)),actual_placement_id=digest(dict(lanes=lanes,placements=actual_placements))))
        if completed_window:
            sink.context.update(completed_window=dict(extra_spools=completed_window,peak_spooled_gops=peak_spooled,
                early_lane_releases=early_releases,early_refills=early_refills,spool_cap_bytes=spool_cap,
                scope='host execution overlap; fixed plan, ordered commit, no physical overlap claim'))
        if global_timing is not None:
            need(global_timing.n==frames,'persistent whole-stream timing extent')
            sink.context.update(global_peak_cpb_bits=global_timing.peak_bits,global_peak_decoder_pool=global_timing.peak_pool)
        return sink.seal(timeout=decode_timeout)
    except BaseException:
        for p,_,_,_ in active.values():
            if p.poll() is None:
                try:os.killpg(p.pid,signal.SIGKILL)
                except ProcessLookupError:pass
        for p,_,_,_ in active.values():p.wait()
        sink.abort();raise


if __name__=='__main__':
    need(len(sys.argv)==3 and sys.argv[1]=='--worker','worker entry only')
    worker(Path(sys.argv[2]))
