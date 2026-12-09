#!/usr/bin/env python3
import pathlib,sys,subprocess as s,time,os,json,statistics
d,m,r=map(pathlib.Path,sys.argv[1:])
rows=[]
def state():return list(map(int,s.check_output(['nvidia-smi','--query-gpu=memory.total,memory.free,memory.used,utilization.gpu','--format=csv,noheader,nounits'],text=True).strip().split(',')))
def idle():
 for _ in range(20):
  a=state()
  if a[2:]==[0,0] and a[1]>=1056 and not s.check_output(['nvidia-smi','--query-compute-apps=pid','--format=csv,noheader,nounits'],text=True).strip():return a
  time.sleep(.25)
 raise RuntimeError('GPU not idle')
for family in ['chain','boundary']:
 for ri,region in enumerate(['420','550']):
  for block in range(3):
   order=['12-serial','12-rolling'][::(-1 if (ri+block)%2 else 1)]
   for arm in order:
    pre=idle();name=f'{family}-{region}-{block}-{arm}';rss=threads=peak=samples=0;avail=2**63-1
    start=time.monotonic_ns();next_gpu=0
    with (r/(name+'.json')).open('w') as out,(r/(name+'.err')).open('w') as err:
     p=s.Popen([str(d/'hetero_qualification_continuous_real'),arm,str(m/(region+'.stream.yuv')),family],stdout=out,stderr=err)
     try:
      while p.poll() is None:
       try:
        st=dict(x.split(':',1) for x in pathlib.Path('/proc/'+str(p.pid)+'/status').read_text().splitlines() if ':' in x)
        rss=max(rss,int(st['VmRSS'].split()[0])*1024);threads=max(threads,int(st['Threads']))
        avail=min(avail,int(next(x for x in pathlib.Path('/proc/meminfo').read_text().splitlines() if x.startswith('MemAvailable:')).split()[1])*1024)
        assert rss<=256*1024**2 and threads+1<=8 and avail>=8*1024**3
        for t in pathlib.Path('/proc/'+str(p.pid)+'/task').iterdir():
         try:assert os.sched_getaffinity(int(t.name))<=set(range(8))
         except ProcessLookupError:pass
        if time.monotonic_ns()>=next_gpu:
         a=state();peak=max(peak,a[2]);assert a[2]<=1056 and a[1]>=1024;next_gpu=time.monotonic_ns()+50_000_000
        samples+=1
       except (FileNotFoundError,ProcessLookupError,KeyError):pass
       assert time.monotonic_ns()-start<90*10**9
       time.sleep(.002)
     finally:
      if p.poll() is None:p.kill();p.wait()
    external=time.monotonic_ns()-start
    assert p.returncode==0,(name,(r/(name+'.err')).read_text())
    data=[json.loads(x) for x in (r/(name+'.json')).read_text().splitlines()]
    assert len(data)==9 and samples
    ws,end=data[:-1],data[-1]
    assert end['windows']==8 and end['session_creations']==1 and end['context_destroyed'] and end['session_mode']=='warm'
    assert [w['window_id'] for w in ws]==list(range(1,9)) and len({w['digest'] for w in ws})==8
    assert end['session_whole_ns']>=sum(w['whole_ns'] for w in ws)+end['final_close_ns']
    for a in ws:
     assert a['exact'] and a['terminal_zero'] and not a['context_destroyed'] and a['window_released'] and a['plan_identity'] and a['commits']==12 and a['session_creations']==1
     assert a['cpu_compute']+a['gpu_compute']==(48 if family=='chain' else 60) and a['cpu_compute'] and a['gpu_compute'] and a['transfers'] and a['h2d_bytes'] and a['d2h_bytes']
     assert a['proofs']==a['cpu_compute']+a['gpu_compute']+a['transfers']+a['commits']
     assert (a['peak_active']==1 if arm=='12-serial' else a['peak_active']>1)
    whole=end['session_whole_ns']
    useful=whole-sum(a['reference_build_ns']+a['reference_recheck_ns'] for a in ws)
    assert useful>=sum(a['checked_total_ns'] for a in ws)+end['final_close_ns'] and useful>0
    overlap=all(max(a['cpu_gpu_overlap_estimate_ns'],a['cpu_dma_overlap_estimate_ns'])>2*a['anchor_bracket_ns'] for a in ws)
    rows.append(dict(region=region,block=block,family=family,arm=arm,windows=ws,summary=end,whole_ns=whole,useful_ns=useful,wall_ns=sum(a['wall_ns'] for a in ws),proofs=sum(a['proofs'] for a in ws),retired=sum(a['retired'] for a in ws),overlap_observed=overlap,external_ns=external,pre=pre,post=idle(),sampled_rss=rss,threads=threads,peak_sampled_gpu=peak,min_available=avail,samples=samples))
    (r/'paired.json').write_text(json.dumps(rows,indent=2)+'\n')
    print(name,useful,whole,overlap,flush=True)
result=[]
for family in ['chain','boundary']:
 pairs=[]
 for region in ['420','550']:
  for block in range(3):
   a,b=[next(x for x in rows if x['family']==family and x['region']==region and x['block']==block and x['arm']==arm) for arm in ['12-serial','12-rolling']]
   for x,y in zip(a['windows'],b['windows']):
    for k in ['plan_digest','digest','cpu_compute','gpu_compute','commits','transfers','proofs','retired','h2d_bytes','d2h_bytes','resident_device_bytes','resident_host_bytes','resident_pinned_bytes']:assert x[k]==y[k],(family,region,block,k)
   pairs.append(dict(region=region,block=block,ratio=b['useful_ns']/a['useful_ns'],whole_ratio=b['whole_ns']/a['whole_ns'],external_ratio=b['external_ns']/a['external_ns'],executor_ratio=b['wall_ns']/a['wall_ns'],overlap=b['overlap_observed']))
 ratios=[x['ratio'] for x in pairs]
 regional={region:statistics.median(x['ratio'] for x in pairs if x['region']==region) for region in ['420','550']}
 passed=statistics.median(ratios)<=.95 and max(ratios)<=.98 and all(x<=.95 for x in regional.values()) and all(x['overlap'] for x in pairs)
 result.append(dict(family=family,pairs=pairs,median=statistics.median(ratios),range=[min(ratios),max(ratios)],regional=regional,whole_median=statistics.median(x['whole_ratio'] for x in pairs),external_median=statistics.median(x['external_ratio'] for x in pairs),executor_median=statistics.median(x['executor_ratio'] for x in pairs),passed=passed))
(r/'decision.json').write_text(json.dumps(result,indent=2)+'\n')
print('RESULT='+json.dumps(result,separators=(',',':')))
print('TOTAL='+json.dumps(dict(runs=len(rows),proofs=sum(x['proofs'] for x in rows),retired=sum(x['retired'] for x in rows),peak_gpu=max(x['peak_sampled_gpu'] for x in rows),peak_rss=max(x['sampled_rss'] for x in rows))))
