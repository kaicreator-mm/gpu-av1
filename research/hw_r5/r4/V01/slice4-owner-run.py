import pathlib,sys,subprocess as s,json,hashlib,struct
r,p,o,alg=map(pathlib.Path,sys.argv[1:]); original=json.loads((p/'observations.json').read_text()); rows=[]
def sha(f):
 with f.open('rb') as x:return hashlib.file_digest(x,'sha256').hexdigest()
def run(name,args):
 with (r/(name+'.log')).open('w') as out,(r/(name+'.err')).open('w') as err:
  z=s.run(['/usr/bin/time','-v']+list(map(str,args)),stdout=out,stderr=err,timeout=60)
 assert z.returncode==0,(name,(r/(name+'.err')).read_text()[-2000:])
 rss=int(next(a for a in (r/(name+'.err')).read_text().splitlines() if 'Maximum resident set size' in a).rsplit(':',1)[1]);assert rss<=256*1024
 return rss
for old in original:
 tag=old['tag'];w,h=old['geometry'];src=pathlib.Path('/home/cc/build/hw-r5-h2-positive.hprlOl/small.yuv') if tag=='small' else p/(tag+'-source.yuv')
 assert sha(src)==old['source_sha256']
 rss=run(tag,[o/'ip_semantic_real',alg,src,w,h,r/tag])
 x=[json.loads(a) for a in (r/(tag+'.log')).read_text().splitlines()]
 sb=old['frames'][1]['sb'];a=x[0];assert a['semantic_tasks']==3*sb+10 and a['windows']==2*((sb+3)//4)+6 and a['actual_cpu'] and a['finalizations']==2 and a['published_frames']==2 and a['reference_imports']==1 and a['payload_created']==a['payload_retired']==sb
 for ext in ('ivf','yuv','ledger','proposals','tile'):
  expected=p/(tag+'-session'+('-f1' if ext in ('ledger','proposals','tile') else '')+'.'+ext)
  assert (r/(tag+'.'+ext)).read_bytes()==expected.read_bytes(),(tag,ext)
 for ext in ('ledger','proposals','tile'):assert (r/(tag+'-key.'+ext)).read_bytes()==(p/(tag+'-session-f0.'+ext)).read_bytes(),(tag,ext)
 for dec in ('libaom-av1','libdav1d'):
  out=r/(tag+'-'+dec+'.yuv')
  run(tag+'-'+dec,['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-threads','1','-c:v',dec,'-i',r/(tag+'.ivf'),'-map','0:v:0','-an','-pix_fmt','yuv420p','-f','rawvideo',out])
  assert out.read_bytes()==(r/(tag+'.yuv')).read_bytes()
 abi=tag+'-abi';rss=max(rss,run(abi,[o/'ip_session_real',alg,src,w,h,r/abi]))
 y=[json.loads(a) for a in (r/(abi+'.log')).read_text().splitlines()];assert y[:2]==old['frames'] and y[-1]=={'lifecycle':'PASS','frames':2}
 for ext in ('ivf','yuv'):assert (r/(abi+'.'+ext)).read_bytes()==(r/(tag+'.'+ext)).read_bytes()
 for i in (0,1):
  for ext in ('ledger','proposals','tile'):assert (r/(abi+'-f'+str(i)+'.'+ext)).read_bytes()==(r/(tag+('-key' if i==0 else '')+'.'+ext)).read_bytes()
 ivf=(r/(tag+'.ivf')).read_bytes();size,pts=struct.unpack_from('<IQ',ivf,32);assert pts==0
 run(tag+'-legacy',[o/'native/key_session_real',alg,src,w,h,r/(tag+'-legacy.packet')])
 assert (r/(tag+'-legacy.packet')).read_bytes()==ivf[44:44+size]
 rows.append(dict(tag=tag,source_sha256=sha(src),semantic=a,codec=x[1],exact=True,dual_decoder_exact=True,abi_exact=True,legacy_exact=True,rss_kib=rss,hashes={q.name:sha(q) for q in r.glob(tag+'*') if q.is_file()}))
 print(tag,a,flush=True);(r/'observations.json').write_text(json.dumps(rows,indent=2)+'\n')
for mode,n,key in [('misuse',6,'misuse_rejected'),('binding-misuse',4,'binding_misuse_rejected')]:
 run(mode,[o/'ip_semantic_real',alg,'/home/cc/build/hw-r5-h2-positive.hprlOl/small.yuv',640,384,r/mode,mode])
 assert json.loads((r/(mode+'.log')).read_text())=={key:n,'exact':True}
 print(mode,(r/(mode+'.log')).read_text(),flush=True)
