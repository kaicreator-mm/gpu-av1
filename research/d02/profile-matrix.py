import subprocess as sp, tempfile, pathlib, hashlib, json, time, statistics, re, random, collections
P=pathlib.Path
def run(a,t=20):return sp.run(a,capture_output=True,check=True,timeout=t)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
ff='/usr/bin/ffmpeg'; w,h,n,fps=320,180,48,30
common=[ff,'-hide_banner','-nostdin','-y']
raw=['-f','rawvideo','-pixel_format','yuv420p','-video_size',f'{w}x{h}','-framerate',str(fps)]
def generate(path,kind):
 if kind=='motion':
  run(common+['-v','error','-f','lavfi','-i',f'testsrc2=size={w}x{h}:rate={fps}','-frames:v',str(n),'-pix_fmt','yuv420p','-f','rawvideo',str(path)]);return
 rng=random.Random(260130)
 with path.open('wb') as f:
  for t in range(n):
   if kind=='screen':
    y=bytearray([218])*(w*h);u=bytearray([112])*(w*h//4);v=bytearray([141])*(w*h//4)
    def rect(x,z,a,b,c):
     for row in range(z,min(z+b,h)):y[row*w+x:row*w+min(x+a,w)]=bytes([c])*min(a,w-x)
    rect(0,0,w,18,40);rect(10,28,80,140,62)
    for row in range(12):
     z=25+row*12
     for col in range(19):
      x=100+col*10
      for r in range(7):
       bits=((row+1)*17+(col+3)*13+r*19+(t//16)*5)&31
       for c in range(5):
        if bits>>c&1:y[(z+r)*w+x+c]=34
    rect(100+(t*3)%120,150,40,12,90)
   else:
    # deterministic dark-range moving noise and a low-contrast moving rectangle
    y=bytearray(rng.randbytes(w*h).translate(bytes(16+(i%32) for i in range(256))))
    u=bytearray(rng.randbytes(w*h//4).translate(bytes(122+(i%13) for i in range(256))))
    v=bytearray(rng.randbytes(w*h//4).translate(bytes(122+(i%13) for i in range(256))))
    x=20+t*3;z=60
    for r in range(z,z+35):y[r*w+x:r*w+x+45]=bytes([57])*45
   f.write(y);f.write(u);f.write(v)
with tempfile.TemporaryDirectory(prefix='gpu-av1-profile-') as tmp:
 d=P(tmp)
 for kind in ('motion','screen','dark_noise'):
  src=d/'src.yuv';generate(src,kind)
  assert src.stat().st_size==w*h*3//2*n
  print(json.dumps(dict(kind=kind,source_sha256=sha(src),frames=n,width=w,height=h,fps=fps)),flush=True)
  for profile in ('intra','lowdelay'):
   for q in (25,32,39,46):
    dst=d/'out.ivf'
    g=['-g','1','-svtav1-params','lp=2'] if profile=='intra' else ['-g','64','-svtav1-params','lp=2:pred-struct=1']
    args=common+['-v','error']+raw+['-i',str(src),'-frames:v',str(n),'-c:v','libsvtav1','-preset','10','-crf',str(q)]+g+['-f','ivf',str(dst)]
    run(args); times=[];hs=[]
    for _ in range(3):
     t=time.perf_counter();run(args);times.append(time.perf_counter()-t);hs.append(sha(dst))
    assert len(set(hs))==1
    probe=json.loads(run(['/usr/bin/ffprobe','-v','error','-select_streams','v:0','-show_entries','frame=key_frame,pict_type','-of','json',str(dst)]).stdout)
    fr=probe['frames'];types=dict(collections.Counter(f['pict_type'] for f in fr));keys=sum(f['key_frame'] for f in fr)
    assert len(fr)==n and (keys==n and types=={'I':n} if profile=='intra' else keys==1 and types=={'I':1,'P':n-1}), (profile,types,keys)
    a=d/'dav.yuv';b=d/'aom.yuv'
    for dec,out in [('libdav1d',a),('libaom-av1',b)]:run(common+['-v','error','-c:v',dec,'-i',str(dst),'-map','0:v:0','-pix_fmt','yuv420p','-f','rawvideo',str(out)])
    assert a.stat().st_size==src.stat().st_size==b.stat().st_size and sha(a)==sha(b)
    ps=run(common+raw+['-i',str(a)]+raw+['-i',str(src),'-lavfi','psnr','-f','null','-']).stderr.decode()
    ss=run(common+raw+['-i',str(a)]+raw+['-i',str(src),'-lavfi','ssim','-f','null','-']).stderr.decode()
    m=re.search(r'PSNR y:([\d.]+|inf) u:([\d.]+|inf) v:([\d.]+|inf) average:([\d.]+|inf)',ps)
    z=re.search(r'SSIM Y:([\d.]+) .* All:([\d.]+)',ss)
    assert m and z and m[4]!='inf',(ps[-500:],ss[-500:])
    print(json.dumps(dict(kind=kind,profile=profile,crf=q,seconds=times,fps_median=n/statistics.median(times),ivf_bytes=dst.stat().st_size,ivf_sha256=hs[0],decoded_sha256=sha(a),psnr_y=m[1],psnr_u=m[2],psnr_v=m[3],psnr_avg=float(m[4]),ssim_all=float(z[2]),keyframes=keys,types=types,dual_decoder_agreement=True)),flush=True)
print("PROFILE_MATRIX_COMPLETE",flush=True)
