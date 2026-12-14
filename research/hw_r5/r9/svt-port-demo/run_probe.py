import os,subprocess,time,hashlib,re,json,statistics
from pathlib import Path
root=Path.cwd()
app=root/'source/Bin/Release/SvtAv1EncApp'
frames=48
src=root/'probe48.yuv'
subprocess.run(['/usr/local/bin/ffmpeg','-hide_banner','-loglevel','error','-y','-f','lavfi','-i','testsrc2=size=1920x1080:rate=30','-frames:v',str(frames),'-pix_fmt','yuv420p','-f','rawvideo',str(src)],check=True)
rows=[]
for preset in [10,8]:
 for rep,order in enumerate([['native','direct','r8'],['r8','direct','native']]):
  for arm in order:
   env=os.environ.copy()
   for k in ['R8_SVT_DEMO_LIB','R9_PROBE_MODE','R8_SVT_DEMO_BACKEND']:env.pop(k,None)
   if arm!='native':env.update(R8_SVT_DEMO_LIB=str(root/'overhead_probe.so'),R9_PROBE_MODE=arm)
   out=root/f'probe-p{preset}-{rep}-{arm}.ivf'
   log=root/f'probe-p{preset}-{rep}-{arm}.log'
   cmd=[str(app),'-i',str(src),'-b',str(out),'-w','1920','-h','1080','-n',str(frames),'--fps','30','--preset',str(preset),'--crf','36','--lp','2']
   t=time.monotonic()
   with log.open('wb') as f:subprocess.run(cmd,env=env,stdout=f,stderr=subprocess.STDOUT,check=True,timeout=75)
   elapsed=time.monotonic()-t
   s=log.read_text(errors='replace')
   p=re.search(r'R9_PROBE calls=(\d+) pixels=(\d+) total_ns=(\d+) compute_ns=(\d+) commit_ns=(\d+) lock_ns=(\d+)',s)
   row=dict(preset=preset,rep=rep,arm=arm,wall_s=elapsed,fps=frames/elapsed,sha256=hashlib.sha256(out.read_bytes()).hexdigest(),bytes=out.stat().st_size)
   if arm!='native':
    assert p and int(p[1])>0
    row.update(zip(['calls','pixels','total_ns','compute_ns','commit_ns','lock_ns'],map(int,p.groups())))
   rows.append(row)
   print(json.dumps(row),flush=True)
   (root/'probe-results.json').write_text(json.dumps(rows,indent=2))
 same=[x for x in rows if x['preset']==preset]
 assert len({x['sha256'] for x in same})==1, 'IVF mismatch'
 print('BITEXACT_PRESET',preset,flush=True)
print('MATCHED_PROBE_PASS',flush=True)
