"""I02 bounded video ingress and exact-decoder/RD evidence, no GPU required.

The codec publishes 30 fps IVF. Source clips are explicitly normalized to that
rate; native 1080 means no spatial resize. Fixed-q measurements are NOT rate
control. Source provenance is supplied by the caller, not inferred by ffprobe.
"""
import argparse,hashlib,json,math,struct,subprocess
from pathlib import Path

PROFILES={(640,384):8,(1920,1080):4,(1920,1088):4}
STREAM_PROFILES=dict(PROFILES);STREAM_PROFILES[(1920,1080)]=8
FPS=30

def need(ok,msg):
    if not ok:raise ValueError(msg)

def sha(b):return hashlib.sha256(b).hexdigest()
def file_sha(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1048576),b''):h.update(b)
    return h.hexdigest()

def run(cmd,timeout=60):
    return subprocess.run([str(x) for x in cmd],check=True,capture_output=True,timeout=timeout).stdout

def frame_size(g):
    need(g in PROFILES,'bounded geometry');return g[0]*g[1]*3//2

def prepare(source,expected_sha,out,geometry,frames,provenance,ffmpeg='ffmpeg',ffprobe='ffprobe',resize=False,stream=False):
    need(provenance in ('synthetic','real_video') and type(frames) is int and 2<=frames<=(STREAM_PROFILES if stream else PROFILES).get(geometry,0),'source scope/frame bound')
    need(source.is_file() and file_sha(source)==expected_sha,'source SHA256')
    probe=json.loads(run([ffprobe,'-v','error','-select_streams','v:0','-show_entries','stream=codec_name,width,height,pix_fmt,avg_frame_rate','-of','json',source],20))['streams']
    need(len(probe)==1,'video stream');s=probe[0];actual=(s['width'],s['height'])
    need(actual==geometry or (resize and geometry==(640,384)),'native geometry required; only explicit 640x384 resize allowed')
    filters=['fps=30']
    if actual!=geometry:filters.append('scale=640:384:flags=lanczos')
    raw=run([ffmpeg,'-nostdin','-v','error','-threads','1','-filter_threads','1','-i',source,'-map','0:v:0','-an','-sn','-dn','-vf',','.join(filters),'-frames:v',frames,'-pix_fmt','yuv420p','-threads','1','-f','rawvideo','pipe:1'])
    need(len(raw)==frame_size(geometry)*frames and file_sha(source)==expected_sha,'exact clip length/source unchanged')
    out.mkdir(parents=True,exist_ok=False);(out/'input.yuv').write_bytes(raw)
    receipt=dict(schema='hw-r2.i02.input.v1',source_sha256=expected_sha,provenance=provenance,source_stream=s,geometry=list(geometry),frames=frames,fps=FPS,resize=actual!=geometry,filters=filters,input_sha256=sha(raw),bytes=len(raw),ffmpeg_version=run([ffmpeg,'-version'],10).decode().splitlines()[0],ffprobe_version=run([ffprobe,'-version'],10).decode().splitlines()[0])
    (out/'input.json').write_text(json.dumps(receipt,indent=2,sort_keys=True)+'\n');return receipt

def ivf_info(blob,g,n):
    need(len(blob)>=32,'IVF header');magic,version,hs,fourcc,w,h,rate,scale,count,reserved=struct.unpack_from('<4sHH4sHHIIII',blob)
    need((magic,version,hs,fourcc,w,h,rate,scale,count)==(b'DKIF',0,32,b'AV01',*g,FPS,1,n),'IVF visible geometry/timing/count')
    off=32;packets=[]
    for i in range(n):
        need(off+12<=len(blob),'IVF packet header');size,stamp=struct.unpack_from('<IQ',blob,off);off+=12
        need(size>0 and stamp==i and off+size<=len(blob),'IVF packet length/timestamp');packets.append(size);off+=size
    need(off==len(blob),'IVF trailing bytes')
    return dict(packet_bytes=packets,payload_bitrate_bps=sum(packets)*8*FPS/n,container_bitrate_bps=len(blob)*8*FPS/n,duration_seconds=n/FPS)

def quality(raw,recon,g,n):
    size=frame_size(g);need(len(raw)==len(recon)==n*size,'visible YUV420 extent')
    y=g[0]*g[1];lengths=(y,y//4,y//4);sse=[0,0,0];per=[]
    for i in range(n):
        off=i*size;row=[]
        for j,l in enumerate(lengths):
            v=sum((a-b)**2 for a,b in zip(raw[off:off+l],recon[off:off+l]));sse[j]+=v;row.append(v);off+=l
        per.append(row)
    def metric(e,k):return dict(sse=e,samples=k,mse=e/k,psnr_db=None if e==0 else 10*math.log10(255**2*k/e),lossless=e==0)
    return dict(planes={name:metric(e,n*l) for name,e,l in zip(('Y','U','V'),sse,lengths)},all_samples=metric(sum(sse),n*size),frame_plane_sse=per)

def evaluate(input_dir,encoded,decoders,out):
    p=json.loads((input_dir/'input.json').read_text());raw=(input_dir/'input.yuv').read_bytes();need(p['schema']=='hw-r2.i02.input.v1' and p['fps']==FPS and sha(raw)==p['input_sha256'],'input receipt')
    g=tuple(p['geometry']);n=p['frames'];need(2<=n<=PROFILES.get(g,0),'bounded frame count');v=(encoded/'output.ivf').read_bytes();y=(encoded/'recon.yuv').read_bytes();r=json.loads((encoded/'report.json').read_text())
    need((r['geometry'],r['frames'],r['input_sha256'],r['ivf_sha256'],r['recon_sha256'],r['bytes'])==(list(g),n,sha(raw),sha(v),sha(y),len(v)),'encoder receipt binding')
    keys=r['keys'];need(keys and keys[0]==0 and keys==sorted(set(keys)) and all(type(x) is int and 0<=x<n for x in keys),'key schedule')
    q=r['qindex'];need(type(q) is int and q in range(128,241,16),'fixed-q profile');wall=r['metrics']['wall_ms'];need(type(wall) in (int,float) and math.isfinite(wall) and wall>0,'encoder wall')
    rates=ivf_info(v,g,n);metrics=quality(raw,y,g,n)
    out.mkdir(parents=True,exist_ok=False);ivf=(encoded/'output.ivf').resolve();proof={}
    for name,path,expected in decoders:
        need(name in ('aomdec','dav1d') and name not in proof and file_sha(path)==expected,'pinned decoder '+name);dest=(out/(name+'.yuv')).resolve()
        args=['--i420','--rawvideo','--threads=1','-o',dest,ivf] if name=='aomdec' else ['-q','--threads','1','--strict','1','--muxer','yuv','-i',ivf,'-o',dest]
        run([path,*args]);need(dest.read_bytes()==y and file_sha(path)==expected,'fresh decoder exact '+name);proof[name]=dict(sha256=expected,recon_sha256=sha(y))
    need(set(proof)=={'aomdec','dav1d'},'two pinned decoders')
    report=dict(schema='hw-r2.i02.fixed-q.v1',input=p,encoder_receipt_sha256=file_sha(encoded/'report.json'),ivf_sha256=sha(v),recon_sha256=sha(y),qindex=q,keys=keys,wall_ms=wall,encode_fps=n*1000/wall,rate=rates,quality=metrics,dual_decoder_exact=True,decoders=proof,physical_cuda=bool(r.get('before') is not None and r['metrics'].get('device') is not None),rate_control_qualified=False,promotion=False)
    (out/'report.json').write_text(json.dumps(report,indent=2,sort_keys=True)+'\n');return report

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True);a=sub.add_parser('prepare');a.add_argument('--source',type=Path,required=True);a.add_argument('--source-sha256',required=True);a.add_argument('--out',type=Path,required=True);a.add_argument('--geometry',choices=['640x384','1920x1080','1920x1088'],required=True);a.add_argument('--frames',type=int,required=True);a.add_argument('--provenance',choices=['synthetic','real_video'],required=True);a.add_argument('--resize',action='store_true');a.add_argument('--stream',action='store_true',help='bounded multi-GOP qualification input');a.add_argument('--ffmpeg',default='ffmpeg');a.add_argument('--ffprobe',default='ffprobe');b=sub.add_parser('evaluate');b.add_argument('--input-dir',type=Path,required=True);b.add_argument('--encoded',type=Path,required=True);b.add_argument('--out',type=Path,required=True);b.add_argument('--bin-dir',type=Path,required=True);b.add_argument('--decoder-sha256',nargs=2,required=True);x=p.parse_args()
    r=prepare(x.source,x.source_sha256,x.out,tuple(map(int,x.geometry.split('x'))),x.frames,x.provenance,x.ffmpeg,x.ffprobe,x.resize,x.stream) if x.command=='prepare' else evaluate(x.input_dir,x.encoded,[(n,x.bin_dir/n,h) for n,h in zip(('aomdec','dav1d'),x.decoder_sha256)],x.out)
    print(json.dumps(r,sort_keys=True))
if __name__=='__main__':main()
