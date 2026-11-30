import subprocess as s, tempfile, pathlib as p, hashlib, json, time, statistics, re
def run(args, timeout=20):
    return s.run(args,check=True,capture_output=True,timeout=timeout)
def sha(path):return hashlib.sha256(path.read_bytes()).hexdigest()
ff='/usr/bin/ffmpeg'; w,h,n,fps=640,360,60,30
common=[ff,'-hide_banner','-nostdin','-y']
raw=['-f','rawvideo','-pixel_format','yuv420p','-video_size',f'{w}x{h}','-framerate',str(fps)]
with tempfile.TemporaryDirectory(prefix='gpu-av1-rd-pilot-') as tmp:
 d=p.Path(tmp); src=d/'source.yuv'
 run(common+['-v','error','-f','lavfi','-i',f'testsrc2=size={w}x{h}:rate={fps}','-frames:v',str(n),'-pix_fmt','yuv420p','-f','rawvideo',str(src)])
 assert src.stat().st_size==w*h*3//2*n
 print(json.dumps(dict(source_sha256=sha(src),frames=n,width=w,height=h,fps=fps,ffmpeg_sha256=sha(p.Path(ff)))),flush=True)
 for preset in (8,10):
  for q in (25,32,39,46):
   dst=d/'out.ivf'; args=common+['-v','error']+raw+['-i',str(src),'-frames:v',str(n),'-c:v','libsvtav1','-preset',str(preset),'-crf',str(q),'-svtav1-params','lp=2','-f','ivf',str(dst)]
   run(args); times=[]; hashes=[]
   for _ in range(3):
    t=time.perf_counter();run(args);times.append(time.perf_counter()-t);hashes.append(sha(dst))
   assert len(set(hashes))==1
   a=d/'dav.yuv';b=d/'aom.yuv'
   for dec,out in [('libdav1d',a),('libaom-av1',b)]:
    run(common+['-v','error','-c:v',dec,'-i',str(dst),'-map','0:v:0','-pix_fmt','yuv420p','-f','rawvideo',str(out)])
   assert a.stat().st_size==src.stat().st_size==b.stat().st_size
   assert sha(a)==sha(b)
   # Compute exact SSE over luma/chroma from FFmpeg PSNR output and SSIM separately.
   ps=run(common+raw+['-i',str(a)]+raw+['-i',str(src),'-lavfi','psnr','-f','null','-']).stderr.decode()
   ss=run(common+raw+['-i',str(a)]+raw+['-i',str(src),'-lavfi','ssim','-f','null','-']).stderr.decode()
   m=re.search(r'PSNR y:([\d.]+) u:([\d.]+) v:([\d.]+) average:([\d.]+)',ps)
   z=re.search(r'SSIM Y:([\d.]+) .* All:([\d.]+)',ss)
   assert m and z,(ps[-500:],ss[-500:])
   print(json.dumps(dict(preset=preset,crf=q,seconds=times,fps_median=n/statistics.median(times),ivf_bytes=dst.stat().st_size,ivf_sha256=hashes[0],decoded_sha256=sha(a),psnr_y=float(m[1]),psnr_u=float(m[2]),psnr_v=float(m[3]),psnr_avg=float(m[4]),ssim_y=float(z[1]),ssim_all=float(z[2]),dual_decoder_agreement=True)),flush=True)
print('D02_RD_PILOT_COMPLETE',flush=True)
