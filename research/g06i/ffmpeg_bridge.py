"""Bounded FFmpeg file adapter, not a native libavcodec encoder.
Decode and normalize with FFmpeg, reuse the existing codec CLI, verify with
pinned independent decoders, stream-copy to MP4 and verify decoded pixels.
Publish a complete directory only after all stages succeed.
"""
import argparse,json,os,subprocess,sys,tempfile,time
from pathlib import Path
from video_qualification import prepare,evaluate,file_sha,need,run,PROFILES
from stream_quality import evaluate_stream
HERE=Path(__file__).resolve().parent

def transcode(source,source_sha256,out,geometry,frames,qindex,gop,decoders,*,resize=False,provenance='real_video',gpu=False,target_bps=None,rate_mode='feedback',ffmpeg='ffmpeg',ffprobe='ffprobe'):
    need(geometry in ((640,384),(1920,1080)) and type(frames) is int and 2<=frames<=PROFILES[geometry],'bounded file profile')
    need(type(qindex) is int and qindex in range(128,241,16),'qindex')
    need(type(gop) is int and 2<=gop<=PROFILES[geometry],'GOP profile')
    need(rate_mode in ('feedback','bounded-search') and (rate_mode=='feedback' or target_bps is not None),'rate mode')
    need(target_bps is None or type(target_bps) is int and 0<target_bps<=3000000,'target bitrate')
    need(geometry==(640,384) or (target_bps is None and rate_mode=='feedback'),'native1080 fixed-q only in bridge')
    need(geometry!=(640,384) or gop>=3,'small stream GOP >=3')
    need(not out.exists(),'fresh output directory')
    need(len(decoders)==2 and {n for n,_,_ in decoders}=={'aomdec','dav1d'} and all(file_sha(p)==h for _,p,h in decoders),'pinned decoder pair')
    need(os.sched_getaffinity(0)=={0},'run on pinned CPU0; GPU additionally requires existing bounded systemd scope')
    out.parent.mkdir(parents=True,exist_ok=True);start=time.monotonic()
    with tempfile.TemporaryDirectory(prefix='.gpu-av1-bridge-',dir=out.parent) as t:
        tmp=Path(t);p=tmp/'publish';p.mkdir();inp=tmp/'input';enc=tmp/'encoded';quality=tmp/'quality'
        i=prepare(source,source_sha256,inp,geometry,frames,provenance,ffmpeg,ffprobe,resize)
        common=['--input',str(inp/'input.yuv'),'--out-dir',str(enc),'--geometry',f'{geometry[0]}x{geometry[1]}','--qindex',str(qindex)]
        if geometry==(640,384):
            cmd=[sys.executable,str(HERE/'stream_cli.py'),*common,'--gop',str(gop),'--rate-mode',rate_mode]
            if target_bps is not None:cmd+=['--target-bps',str(target_bps)]
        else:cmd=[sys.executable,str(HERE/'encode_cli.py'),*common,'--keys',','.join(str(x) for x in range(0,frames,gop))]
        if gpu:cmd+=['--gpu','--gpu-residual']
        # Existing codec performs GPU admission and per-session cleanup. Inherit
        # its strict environment; do not bypass scope or idle guard.
        subprocess.run(cmd,check=True,stdout=subprocess.DEVNULL,timeout=120 if gpu else 180)
        q=evaluate_stream(inp,enc,decoders,quality) if geometry==(640,384) else evaluate(inp,enc,decoders,quality)
        mp4=p/'output.mp4';run([ffmpeg,'-nostdin','-v','error','-i',enc/'output.ivf','-map','0:v:0','-c','copy','-an',mp4],30)
        probe=json.loads(run([ffprobe,'-v','error','-select_streams','v:0','-show_entries','stream=codec_name,width,height,avg_frame_rate,nb_frames','-of','json',mp4],15))['streams']
        need(probe==[dict(codec_name='av1',width=geometry[0],height=geometry[1],avg_frame_rate='30/1',nb_frames=str(frames))],'MP4 stream contract')
        raw=run([ffmpeg,'-nostdin','-v','error','-threads','1','-i',mp4,'-map','0:v:0','-pix_fmt','yuv420p','-threads','1','-f','rawvideo','pipe:1'],40)
        need(raw==(enc/'recon.yuv').read_bytes(),'MP4 decoded reconstruction')
        need(file_sha(source)==source_sha256,'source changed')
        for name,src in [('input.json',inp/'input.json'),('encoder.json',enc/'report.json'),('quality.json',quality/'report.json'),('output.ivf',enc/'output.ivf')]: (p/name).write_bytes(src.read_bytes())
        if (enc/'groups.jsonl').is_file():(p/'groups.jsonl').write_bytes((enc/'groups.jsonl').read_bytes())
        r=dict(schema='hw-r2.i03.file-bridge.v1',input=i,quality=q,probe=probe[0],requested_gpu=gpu,mp4_sha256=file_sha(mp4),decoded_exact=True,artifacts={f.name:file_sha(f) for f in p.iterdir()},wall_ms=(time.monotonic()-start)*1000,scope='bounded video-only 30fps file adapter; not native libavcodec, audio, or live streaming',promotion=False)
        (p/'report.json').write_text(json.dumps(r,indent=2,sort_keys=True)+'\n');need(not out.exists(),'destination appeared');p.rename(out);return r

def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--source',type=Path,required=True);p.add_argument('--source-sha256',required=True);p.add_argument('--out',type=Path,required=True);p.add_argument('--geometry',choices=('640x384','1920x1080'),required=True);p.add_argument('--frames',type=int,required=True);p.add_argument('--gop',type=int,default=3);p.add_argument('--qindex',type=int,default=176);p.add_argument('--bin-dir',type=Path,required=True);p.add_argument('--decoder-sha256',nargs=2,required=True);p.add_argument('--resize',action='store_true');p.add_argument('--provenance',choices=('synthetic','real_video'),default='real_video');p.add_argument('--gpu',action='store_true');p.add_argument('--target-bps',type=int);p.add_argument('--rate-mode',choices=('feedback','bounded-search'),default='feedback');a=p.parse_args();r=transcode(a.source,a.source_sha256,a.out,tuple(map(int,a.geometry.split('x'))),a.frames,a.qindex,a.gop,[(n,a.bin_dir/n,h) for n,h in zip(('aomdec','dav1d'),a.decoder_sha256)],resize=a.resize,provenance=a.provenance,gpu=a.gpu,target_bps=a.target_bps,rate_mode=a.rate_mode);print(json.dumps(r,sort_keys=True))
if __name__=='__main__':main()
