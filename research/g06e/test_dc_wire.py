"""Developer controls: actual own reconstruction, dual external decoder, gray regression."""
import dc_wire as m
import base64,sys,subprocess,json,random,math,hashlib
from pathlib import Path
def main():
    p=Path(sys.argv[1]);p.mkdir(exist_ok=False)
    rng=random.Random(1702);rows=[]
    for n in (2,3,4):
        for gray in (True,False):
            raw=bytes([128])*(m.FRAME*n) if gray else b''.join(bytes((x//7+y//9+i*81+z*53)%256 for y in range(h) for x in range(w)) if (i+z)%2 else rng.randbytes(w*h) for i in range(n) for z,(w,h) in enumerate([(192,256),(96,128),(96,128)]))
            if not gray:
                # Strong alternating block colors, saturation, mixed-plane zeros and sign changes.
                raw=bytes([0])*49152+bytes([128])*12288+bytes([255])*12288+raw[m.FRAME:]
            cmd=[sys.executable,'-B',str(Path(m.__file__))]
            a=subprocess.run(cmd,input=raw,capture_output=True,check=True,timeout=25)
            b=subprocess.run(cmd,input=raw,capture_output=True,check=True,timeout=25)
            assert a.stdout==b.stdout and not a.stderr and not b.stderr
            j=json.loads(a.stdout);v=base64.b64decode(j['ivf']);y=base64.b64decode(j['recon']);l=j['ledger']
            assert len(y)==len(raw) and m.sha(raw)==l['input_sha256']
            if gray:assert v==m.prior.encode(raw)[0]
            sse=sum((x-z)**2 for x,z in zip(raw,y))
            assert sse==sum(f['sse'] for f in l['frames'])
            stem=p/f'{n}-{"gray" if gray else "color"}';ivf=stem.with_suffix('.ivf');ivf.write_bytes(v)
            stem.with_suffix('.yuv').write_bytes(y);stem.with_suffix('.json').write_text(a.stdout.decode())
            for dec in ('libaom-av1','libdav1d'):
                d=subprocess.run(['ffmpeg','-v','error','-c:v',dec,'-i',str(ivf),'-f','rawvideo','-pix_fmt','yuv420p','-'],capture_output=True,check=True,timeout=15)
                assert d.stdout==y and not d.stderr,(n,gray,dec,len(d.stdout),len(y),next((i for i,(a,b) in enumerate(zip(d.stdout,y)) if a!=b),None))
            probe=subprocess.run(['ffprobe','-v','error','-show_entries','stream=width,height,profile,level,pix_fmt,r_frame_rate:frame=key_frame,pict_type','-of','json',str(ivf)],capture_output=True,check=True,timeout=15)
            jj=json.loads(probe.stdout);assert jj['streams'][0]==dict(profile='Main',width=192,height=256,pix_fmt='yuv420p',level=0,r_frame_rate='30/1') and jj['frames']==[dict(key_frame=1,pict_type='I')]*n
            trace=subprocess.run(['ffmpeg','-v','info','-i',str(ivf),'-map','0:v','-c','copy','-bsf:v','trace_headers','-f','null','-'],capture_output=True,check=True,timeout=15)
            stem.with_suffix('.trace').write_bytes(trace.stderr)
            row=dict(n=n,gray=gray,ivf_bytes=len(v),sse=sse,psnr=None if not sse else 10*math.log10(65025*len(raw)/sse),symbols=sum(len(f['tile']['symbols']) for f in l['frames']),max_q=max(abs(t['q']) for f in l['frames'] for b in f['blocks'] for t in b['planes']),ivf_sha=m.sha(v),recon_sha=m.sha(y));rows.append(row);print(json.dumps(row),flush=True)
    for q in [-1023,-15,-14,-6,-3,-2,-1,0,1,2,3,6,14,15,1023]:
        t,l=m.entropy([[q,-q,q]]*12);assert 2<=l['payload_bytes']<=1915
    for k in (0,1,m.FRAME,m.FRAME*2-1,m.FRAME*4+1,m.FRAME*5):
        a=subprocess.run([sys.executable,'-B',str(Path(m.__file__))],input=bytes(k),capture_output=True,timeout=10)
        assert a.returncode==2 and not a.stdout
    print('E02_DEV_PASS 6 streams 18 frames 12 dual decoder runs 15 forced entropy controls 6 invalid',flush=True)
if __name__=='__main__':main()
