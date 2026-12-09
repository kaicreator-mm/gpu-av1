#!/usr/bin/env python3
# O04 owner-side finite paired experiment; no production cost authority.
import pathlib,sys,subprocess as s,time,os,json,statistics,hashlib
d,m,r,stage=map(str,sys.argv[1:])
d,m,r=map(pathlib.Path,(d,m,r));assert stage in ('calibration','holdout')
region='420' if stage=='calibration' else '550'
assert not (r/(stage+'.json')).exists()
baseline={'tight':'2x16','roomy':'2x24'}
arms={'tight':['2x16','1x24'],'roomy':['2x24','2x16','1x24']}
# Historical aggregate effective rates are reference-only and may order
# exploration, not grant current cost qualification or resource authority.
history=json.loads((d/'research/hw_r5/r4/O03/HISTORICAL_COST_OBSERVATIONS.json').read_text())
assert history['status']=='EXTRACTED_REFERENCE_ONLY'
seeds={}
for arm in ('1x24','2x16','2x24'):
 slots,batch=map(int,arm.split('x'));refs=[]
 for shape,count in ((32,192),(64,128)):
  rid=f'M66b-compute-{shape}-gpu-{slots}-{batch}'
  record=next(x for x in history['records'] if x['id']==rid)
  assert record['qualification']=='reference_only' and record['unit']=='groups/s'
  rate=record['summary']['median'];assert rate>0
  refs.append(dict(id=rid,groups=count,historical_rate=rate))
 seeds[arm]=dict(references=refs,ordering_hint=sum(x['groups']/x['historical_rate'] for x in refs))
for p in arms:
 arms[p]=[baseline[p]]+sorted((a for a in arms[p] if a!=baseline[p]),key=lambda a:seeds[a]['ordering_hint'])
(r/(stage+'-historical-seeds.json')).write_text(json.dumps(dict(qualification='reference_only',seeds=seeds,initial_arms=arms),indent=2)+'\n')
if stage=='holdout':
 frozen=json.loads((r/'calibration-selection.json').read_text())
 assert [x['pressure'] for x in frozen]==['tight','roomy']
 for x in frozen:
  p=x['pressure'];challenger=x['chosen'] if x['chosen']!=baseline[p] else x['challenger']
  assert challenger in arms[p] and challenger!=baseline[p]
  arms[p]=[baseline[p],challenger]
rows=[]
expected={}
for line in (m/'long-frozen.sha256').read_text().splitlines():
 digest,path=line.split(None,1)
 expected[path.strip()]=digest
def state():return list(map(int,s.check_output(['nvidia-smi','--query-gpu=memory.total,memory.free,memory.used,utilization.gpu','--format=csv,noheader,nounits'],text=True).strip().split(',')))
def idle():
 for _ in range(20):
  a=state()
  if a[2:]==[0,0] and a[1]>=1056 and not s.check_output(['nvidia-smi','--query-compute-apps=pid','--format=csv,noheader,nounits'],text=True).strip():return a
  time.sleep(.25)
 raise RuntimeError('GPU not idle')
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
for pressure in ['tight','roomy']:
 for block in range(3):
  order=arms[pressure][block%len(arms[pressure]):]+arms[pressure][:block%len(arms[pressure])]
  # Two arms alternate AB/BA; three arms rotate through positions.
  if len(arms[pressure])==2:order=arms[pressure][::(-1 if block%2 else 1)]
  for arm in order:
   pre=idle();name=f'{stage}-{pressure}-{block}-{arm}';rss=threads=peak=samples=0;avail=2**63-1
   prefix=r/name
   start=time.monotonic_ns();next_gpu=0
   with (r/(name+'.jsonl')).open('w') as out,(r/(name+'.err')).open('w') as err:
    p=s.Popen([str(d/'build/hetero_search_media_real'),'/home/cc/build/hw-r4-e02.pevGAw/resident.cubin','/home/cc/build/hw-r4-e02.pevGAw/pinned-native.so',str(m/'media'/(region+'.stream.yuv')),str(m/'oracle'/(region+'-cpu-recreate-')),'128',arm,str(prefix),pressure,str(m/'calibration.tsv')],stdout=out,stderr=err)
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
      assert time.monotonic_ns()-start<60*10**9
      time.sleep(.002)
    finally:
     if p.poll() is None:p.kill();p.wait()
   external=time.monotonic_ns()-start
   assert p.returncode==0,(name,(r/(name+'.err')).read_text())
   a=json.loads((r/(name+'.jsonl')).read_text())
   slots,batch=map(int,arm.split('x'));gpu_tasks=24 if batch==16 else 16
   assert a['mode']==arm and a['pairs']==128 and a['slots']==slots and a['batch_limit']==batch and a['cpu_batches']==128*24 and a['gpu_groups']==128*320 and a['gpu_candidates']==2*a['gpu_groups'] and a['gpu_batches']==128*gpu_tasks
   assert a['proofs']==128*(24+gpu_tasks)+128*gpu_tasks+127 and a['dma_count']==127 and a['injected_generations']==a['retired_generations']==64 and a['descriptor_peak']<=256 and a['history_peak']<=256
   assert a['exact'] and a['terminal_zero'] and a['context_destroyed'] and a['whole_ns']>=a['service_ns'] and samples
   assert a['frame_h2d']==129*608*1080*3//2 and a['rss_bytes']<=256*1024**2
   # Persist exact per-frame hashes before removing only new outputs.
   hashes=[]
   for i in range(128):
    p=r/(name+'-'+str(i)+'.bin')
    assert p.stat().st_size==819200
    h=sha(p);assert h==expected[f'oracle/{region}-cpu-recreate-{i}.bin']==expected[f'oracle/{region}-cpu-reuse-{i}.bin']
    hashes.append(h)
   (r/(name+'.sha256')).write_text('\n'.join(hashes)+'\n')
   for i in range(128):(r/(name+'-'+str(i)+'.bin')).unlink()
   rows.append(dict(pressure=pressure,block=block,region=region,arm=arm,**a,external_ns=external,output_digest=hashlib.sha256(''.join(hashes).encode()).hexdigest(),pre=pre,post=idle(),sampled_rss=rss,threads=threads,peak_sampled_gpu=peak,min_available=avail,samples=samples))
   (r/(stage+'.json')).write_text(json.dumps(rows,indent=2)+'\n')
   print(name,external,a['whole_ns'],a['service_ns'],flush=True)
result=[]
for pressure in ['tight','roomy']:
 group=[x for x in rows if x['pressure']==pressure]
 assert len({x['output_digest'] for x in group})==1
 for k in ['cpu_batches','gpu_groups','gpu_candidates','frame_h2d','dma_count']:assert len({x[k] for x in group})==1,k
 comparisons=[]
 for arm in arms[pressure]:
  if arm==baseline[pressure]:continue
  ratios=[];service=[]
  for block in range(3):
   a=next(x for x in group if x['block']==block and x['arm']==baseline[pressure]);b=next(x for x in group if x['block']==block and x['arm']==arm)
   ratios.append(b['external_ns']/a['external_ns']);service.append(b['service_ns']/a['service_ns'])
  comparisons.append(dict(arm=arm,ratios=ratios,median=statistics.median(ratios),service_median=statistics.median(service),passed=statistics.median(ratios)<=.95 and max(ratios)<=.98))
 ranked=sorted(comparisons,key=lambda x:x['median']);winner=next((x['arm'] for x in ranked if x['passed']),baseline[pressure])
 if stage=='holdout':
  prior=next(x for x in frozen if x['pressure']==pressure)
  if prior['chosen']==baseline[pressure] or winner!=prior['chosen']:winner=baseline[pressure]
 result.append(dict(pressure=pressure,baseline=baseline[pressure],chosen=winner,challenger=ranked[0]['arm'],comparisons=comparisons))
(r/(stage+('-selection.json' if stage=='calibration' else '-result.json'))).write_text(json.dumps(result,indent=2)+'\n')
print('RESULT='+json.dumps(result,separators=(',',':')))
print('TOTAL='+json.dumps(dict(processes=len(rows),pairs=len(rows)*128,groups=len(rows)*65536,proofs=sum(x['proofs'] for x in rows),peak_gpu=max(x['peak_sampled_gpu'] for x in rows),peak_rss=max(x['sampled_rss'] for x in rows))))
