import pathlib,sys,subprocess as s,time,os,json,collections
d,m,r=map(pathlib.Path,sys.argv[1:]);rows=[]
def state():return list(map(int,s.check_output(['nvidia-smi','--query-gpu=memory.total,memory.free,memory.used,utilization.gpu','--format=csv,noheader,nounits'],text=True).strip().split(',')))
def idle():
 for _ in range(20):
  a=state()
  if a[2:]==[0,0] and a[1]>=1056 and not s.check_output(['nvidia-smi','--query-compute-apps=pid','--format=csv,noheader,nounits'],text=True).strip():return a
  time.sleep(.25)
 raise RuntimeError('GPU not idle')
def run(name,args):
 pre=idle();rss=threads=peak=samples=0;avail=2**63-1;start=time.monotonic_ns();next_gpu=0
 with (r/(name+'.jsonl')).open('w') as out,(r/(name+'.err')).open('w') as err:
  p=s.Popen(list(map(str,args)),stdout=out,stderr=err)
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
 assert p.returncode==0,(name,(r/(name+'.err')).read_text())
 data=[json.loads(x) for x in (r/(name+'.jsonl')).read_text().splitlines()]
 assert samples
 rows.append(dict(name=name,data=data,pre=pre,post=idle(),sampled_rss=rss,threads=threads,peak_sampled_gpu=peak,min_available=avail,samples=samples,external_ns=time.monotonic_ns()-start))
 (r/'observations.json').write_text(json.dumps(rows,indent=2)+'\n')
 print(name,data[-1],flush=True)
 return data
a=run('cpu-fault',[r/'build/feedback/hetero_future_feedback_real',m/'430.yuv',m/'510.yuv'])[-1]
assert a['successful']==12 and a['proofs']==36 and a['faults']==2 and a['uncertified']==2 and a['poison_rejects']==10 and a['factory_rejects']==2 and a['rejected']==6 and a['exact'] and a['terminal_zero']
b=run('mixed-pressure',[r/'build/hetero_qualification_pressure_real',m/'430.yuv',m/'510.yuv',r/'raw.jsonl'])
sums=b[-1];contraction=next(x for x in b if x.get('pressure_contraction'))
assert sums['runs']==9 and sums['exact'] and sums['terminal_zero'] and contraction['future_only'] and contraction['exact'] and contraction['roomy_resident_bytes']>contraction['tight_admitted_bytes']>=contraction['tight_resident_bytes']
assert [x['decision'] for x in b if x.get('id') in (5,6,7)]==[3,2,4]
raw=[json.loads(x) for x in (r/'raw.jsonl').read_text().splitlines()]
obs=[x for x in raw if x['type']=='observation'];props=[x for x in raw if x['type']=='proposal']
assert len(obs)==sums['proofs'] and len(props)>0
for x in [y for y in b if 'id' in y]:
 oo=[o for o in obs if o['window_id']==x['id']]
 assert len(oo)==x['proofs'] and len({o['step'] for o in oo})==len(oo) and all(o['key']['pressure']==x['pressure'] and o['version']==x['version'] for o in oo)
for p in props:
 oo=[o for o in obs if o['window_id']==p['source_window'] and o['version']==p['source_version'] and o['snapshot']==p['snapshot'] and o['window_kind']==p['window_kind'] and o['key']==p['key']]
 assert len(oo)>=2 and p['upper_ns']==2*max(o['elapsed_ns'] for o in oo) and p['target_version']==2
print('PRESSURE='+json.dumps(contraction,separators=(',',':')))
print('RAW_REPLAY='+json.dumps(dict(observations=len(obs),proposals=len(props),exact=True)))
for family in ['chain','boundary']:
 for mode in ['fault-first','fault-second']:
  a=run(family+'-'+mode,[d/'build/hetero_search_mixed_real','12-rolling',m/'430.yuv',family,mode])
  pos=1 if mode=='fault-first' else 2
  x=a[-1];assert len(a)==pos and x['fault_window']==pos and x['completed']==pos-1 and x['fault_launches']==1 and all(x[k] for k in ('poisoned','next_rejected','reacquire_rejected','context_destroyed'))
  if pos==2:assert a[0]['exact'] and a[0]['terminal_zero'] and a[0]['window_released']
print('TOTAL='+json.dumps(dict(processes=len(rows),mixed_proofs=sums['proofs'],cpu_proofs=36,post_launch_faults=4,peak_gpu=max(x['peak_sampled_gpu'] for x in rows),peak_rss=max(x['sampled_rss'] for x in rows))))
