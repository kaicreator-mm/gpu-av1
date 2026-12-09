#!/usr/bin/env python3
# Invoke on V100 only under both leases, exact checked native build.
import pathlib,sys,subprocess as s,hashlib,json,struct,os
b,r=map(pathlib.Path,sys.argv[1:]);lib=b/'native'
alg=pathlib.Path('/home/cc/build/hw-r4-e02.pevGAw/pinned-native.so')
small=pathlib.Path('/home/cc/build/hw-r5-h2-positive.hprlOl/small.yuv')
hd=pathlib.Path('/home/cc/build/hw-r4-e02.pevGAw/native44.yuv')
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def equal(a,b):assert a.read_bytes()==b.read_bytes(),(str(a),str(b))
def run(name,args):
 with (r/(name+'.log')).open('w') as out,(r/(name+'.err')).open('w') as err:
  x=s.run(['/usr/bin/time','-v']+list(map(str,args)),stdout=out,stderr=err,timeout=60)
 if x.returncode:raise RuntimeError((name,x.returncode,(r/(name+'.err')).read_text()[-2000:]))
 line=next(x for x in (r/(name+'.err')).read_text().splitlines() if 'Maximum resident set size' in x)
 assert int(line.rsplit(':',1)[1])<=256*1024,(name,line)
def path(prefix,ext):return r/(prefix+ext)
def verify(tag,src,w,h,expected=None):
 ref=tag+'-reference';key=tag+'-key';out=tag+'-session'
 run(ref,[lib/'inter_real',alg,src,w,h,r/ref,'serial'])
 run(key,[lib/'key_real',alg,src,w,h,r/key])
 run(out,[r/'ip_session_real',alg,src,w,h,r/out])
 for ext in ['.ivf','.yuv']:equal(path(ref,ext),path(out,ext))
 for ext in ['.ledger','.proposals','.tile']:
  equal(path(key,ext),path(out+'-f0',ext));equal(path(ref,ext),path(out+'-f1',ext))
 n=w*h*3//2
 assert path(out,'.yuv').stat().st_size==2*n
 assert path(key,'.yuv').read_bytes()==path(out,'.yuv').read_bytes()[:n]
 ivf=path(out,'.ivf').read_bytes();size,pts=struct.unpack_from('<IQ',ivf,32);assert pts==0
 run(tag+'-legacy',[lib/'key_session_real',alg,src,w,h,path(tag,'-legacy.packet')])
 assert path(tag,'-legacy.packet').read_bytes()==ivf[44:44+size]
 if expected:
  for ext,digest in expected.items():assert sha(path(out,ext))==digest,(tag,ext)
 for dec in ['libaom-av1','libdav1d']:
  decoded=path(tag,'-'+dec+'.yuv')
  run(tag+'-'+dec,['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-threads','1','-c:v',dec,'-i',path(out,'.ivf'),'-map','0:v:0','-an','-pix_fmt','yuv420p','-f','rawvideo',decoded])
  equal(decoded,path(out,'.yuv'))
 rows=[json.loads(x) for x in path(out,'.log').read_text().splitlines()]
 assert [x['frame'] for x in rows[:2]]==[0,1] and rows[-1]=={'lifecycle':'PASS','frames':2}
 result=dict(tag=tag,geometry=[w,h],source_sha256=sha(src),frames=rows[:2],lifecycle=True,dual_decoder_exact=True,serial_exact=True,legacy_key_exact=True,hashes={x.name:sha(x) for x in sorted(r.glob(tag+'-*')) if x.is_file()})
 print(json.dumps(result,separators=(',',':')),flush=True)
 return result
assert sha(alg)=='3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe'
assert sha(small)=='b422499a5225796bcc20cc092c9c6fd1b9b71e52c5c79cbe62dcd068d5488b96'
# Use exactly the original two-frame prefix; never mutate reference.
hd2=r/'hd-source.yuv'
with hd.open('rb') as f:hd2.write_bytes(f.read(6220800))
assert sha(hd2)=='e7a56ee4b79440705c547783696e3f9e249de844672e0548d34f2550fd1e9eef'
results=[]
for tag,src,w,h,expected in [
 ('small',small,640,384,{'.ivf':'5cf054a486dad6e4ed4ff273f3374c641ccab4b6a2b19bfd657146347c859d52','.yuv':'78a9a1e8f381097386e7a7b4e6269c23d5d9458dc4f057a309dd1c2088fe8c05','-f1.ledger':'0b5742cb0ab9d9e84a8594351945f84ab616e17b8b2d0522b78fa2f51dea1735','-f1.proposals':'867995d10f2823501ef3637bab127b04438dd9bfa74a4ba819242cea1a1318ef','-f1.tile':'bbe002d7a1525cbadd496022c0b8251255c81a9b4aca82f4aa62eb25ad3e9eb9'}),
 ('hd',hd2,1920,1080,{'.ivf':'9d699aaad3e06f8ce3dc766f95660468d50975d29de00113dfeac62a3abcbdc9','.yuv':'e1f30c94534131b7b2666894527cc00a243af6a68a1e28179328a57be273c068','-f1.ledger':'f0df7a3d0c479a1415a75e3dadcf0717271415ef6f4735eaef1a0f4efa7f09ba','-f1.proposals':'2f3b3351989334861ce5d411d20ec17221e2363bb0ccdf1b3b0d3ead1f4c2399','-f1.tile':'01255b1e51feb1405938326ba14ac4d45cfab1e41cf862c9a8bdaffe3d2a22b5'})]:
 results.append(verify(tag,src,w,h,expected))
 (r/'observations.json').write_text(json.dumps(results,indent=2)+'\n')
# Separate prospectively fixed real-video diagnostic, not a replacement
# for exact historical fixtures. A profile rejection is retained as HOLD.
media=pathlib.Path('/home/cc/media/VID_20251219_081113.mp4')
for tag,w,h in [('real-small',640,384),('real-hd',1920,1080)]:
 src=path(tag,'-source.yuv')
 run(tag+'-decode',['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-threads','1','-ss','420','-i',media,'-map','0:v:0','-an','-frames:v','2','-vf',f'scale={w}:{h}:force_original_aspect_ratio=decrease:force_divisible_by=2,pad={w}:{h}:(ow-iw)/2:(oh-ih)/2,setsar=1','-pix_fmt','yuv420p','-f','rawvideo',src])
 assert src.stat().st_size==w*h*3
 print(json.dumps(dict(tag=tag,source_sha256=sha(src),media=str(media),seek_s=420,geometry=[w,h]),separators=(',',':')),flush=True)
 try:results.append(verify(tag,src,w,h))
 except (RuntimeError,AssertionError) as e:
  results.append(dict(tag=tag,status='HOLD',error=str(e),source_sha256=sha(src)))
  print(json.dumps(results[-1],separators=(',',':')),flush=True)
 (r/'observations.json').write_text(json.dumps(results,indent=2)+'\n')
