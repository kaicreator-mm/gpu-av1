"""I02 closed-GOP rate-feedback evidence. Reuse the existing stream codec/controller.
Bounded input clip; independently account for actual IVF packets and GOP receipts.
A target is not a promise; report error even when the controller misses it.
"""
import argparse,json,math,struct
from pathlib import Path
from video_qualification import FPS,PROFILES,STREAM_PROFILES,need,sha,file_sha,frame_size,ivf_info,quality,run
from rate_control import RateControl,check
from rate_search import BoundedSearch

def audit_groups(blob,recon,g,frames,rows,report):
    info=ivf_info(blob,g,frames);size=frame_size(g);pos=32;first=0;accounted=0;rc=None;result=[]
    need(type(report['gop']) is int and 3<=report['gop']<=PROFILES[g] and len(rows)==report['groups']>0,'group contract')
    mode=report.get('rate_mode','feedback');need(mode in ('feedback','bounded-search') and (mode=='feedback' or report['target_bps'] is not None),'rate mode')
    for i,row in enumerate(rows):
        k=row['frames'];q=check(row['qindex']);need(row['group']==i and row['first']==first and type(k) is int and 2<=k<=report['gop'] and first+k<=frames,'GOP extent')
        # Reconstruct original per-GOP IVF (local timestamps) from published bytes.
        local=bytearray(struct.pack('<4sHH4sHHIIII',b'DKIF',0,32,b'AV01',*g,FPS,1,k,0));bits=0
        for j in range(k):
            length,stamp=struct.unpack_from('<IQ',blob,pos);need(stamp==first+j,'GOP timestamp');packet=blob[pos+12:pos+12+length];pos+=12+length;bits+=8*(12+length);local.extend(struct.pack('<IQ',length,j));local.extend(packet)
        need(sha(local)==row['ivf_sha256'] and sha(recon[first*size:(first+k)*size])==row['recon_sha256'],'GOP published bytes binding')
        feedback=row['rate_control'];target=report['target_bps']
        if target is not None:
            if mode=='bounded-search':
                if rc is None:rc=BoundedSearch(target,report['initial_qindex'],frames)
                trials=row['rate_trials'];attempts=[(t['qindex'],t['bits']) for t in trials];expected=rc.choose(k,attempts)
                need(feedback==expected and q==expected['qindex'] and bits==expected['actual_bits'],'bounded search feedback mismatch')
                selected=[t for t in trials if t['qindex']==q];need(len(selected)==1 and selected[0]['ivf_sha256']==row['ivf_sha256'] and selected[0]['recon_sha256']==row['recon_sha256'] and selected[0]['metrics']==row['metrics'],'selected trial binding')
            else:
                need('rate_trials' not in row,'unexpected trials')
                if rc is None:rc=RateControl(target,q)
                need(rc.q==q and feedback==rc.update(bits,k),'actual bit feedback mismatch')
        else:
            need(feedback is None and (not result or q==result[0]['qindex']),'fixed q stream')
        accounted+=bits;first+=k;need(row['timing']['frames']==first,'global timing extent')
        result.append(dict(**({'trial_count':len(row['rate_trials']),'trials':[{k:t[k] for k in ('qindex','bits','ivf_sha256','recon_sha256')} for t in row['rate_trials']]} if mode=='bounded-search' else {}),group=i,first=row['first'],frames=k,qindex=q,actual_bits=bits,feedback=feedback,actual_bps=bits*FPS/k))
    need(first==frames and pos==len(blob) and accounted==8*(len(blob)-32) and report['level']==rows[-1]['timing'],'global accounting')
    return dict(groups=result,feedback_accounted_bits=accounted,ivf_header_bits=256,feedback_bitrate_bps=accounted*FPS/frames,**info)

def evaluate_stream(input_dir,encoded,decoders,out):
    p=json.loads((input_dir/'input.json').read_text());raw=(input_dir/'input.yuv').read_bytes();g=tuple(p['geometry']);n=p['frames'];need(p['schema']=='hw-r2.i02.input.v1' and p['fps']==FPS and 2<=n<=STREAM_PROFILES.get(g,0) and len(raw)==frame_size(g)*n and sha(raw)==p['input_sha256'],'input receipt')
    r=json.loads((encoded/'report.json').read_text());v=(encoded/'output.ivf').read_bytes();y=(encoded/'recon.yuv').read_bytes();need(r['schema']=='gpu-av1-file-stream-v1' and (r['geometry'],r['frames'],r['input_sha256'],r['ivf_sha256'],r['recon_sha256'])==(list(g),n,sha(raw),sha(v),sha(y)) and len(y)==len(raw),'stream receipt binding')
    rows=[json.loads(line) for line in (encoded/'groups.jsonl').read_text().splitlines()];rate=audit_groups(v,y,g,n,rows,r);wall=r['wall_ms'];need(type(wall) in (int,float) and math.isfinite(wall) and wall>0,'stream wall')
    target=r['target_bps'];err=None if target is None else (rate['feedback_bitrate_bps']/target-1)*100
    out.mkdir(parents=True,exist_ok=False);proof={};ivf=(encoded/'output.ivf').resolve()
    for name,path,h in decoders:
        need(name in ('aomdec','dav1d') and name not in proof and file_sha(path)==h,'pinned decoder');dest=(out/(name+'.yuv')).resolve();args=['--i420','--rawvideo','--threads=1','-o',dest,ivf] if name=='aomdec' else ['-q','--threads','1','--strict','1','--muxer','yuv','-i',ivf,'-o',dest];run([path,*args]);need(dest.read_bytes()==y and file_sha(path)==h,'fresh decoder exact '+name);proof[name]=dict(sha256=h,recon_sha256=sha(y))
    need(set(proof)=={'aomdec','dav1d'},'two pinned decoders')
    # Device producer data is retained, not used to independently qualify CUDA.
    result=dict(schema='hw-r2.i02.stream-quality.v1',input=p,ivf_sha256=sha(v),recon_sha256=sha(y),encoder_receipt_sha256=file_sha(encoded/'report.json'),groups_receipt_sha256=file_sha(encoded/'groups.jsonl'),target_bps=target,feedback_error_pct=err,rate=rate,quality=quality(raw,y,g,n),wall_ms=wall,encode_fps=n*1000/wall,dual_decoder_exact=True,decoders=proof,producer_device_present=any(x['metrics'].get('device') is not None for x in rows),rate_control_qualified=False,promotion=False)
    (out/'report.json').write_text(json.dumps(result,indent=2,sort_keys=True)+'\n');return result

if __name__=='__main__':
    a=argparse.ArgumentParser(description=__doc__);a.add_argument('--input-dir',type=Path,required=True);a.add_argument('--encoded',type=Path,required=True);a.add_argument('--out',type=Path,required=True);a.add_argument('--bin-dir',type=Path,required=True);a.add_argument('--decoder-sha256',nargs=2,required=True);x=a.parse_args();r=evaluate_stream(x.input_dir,x.encoded,[(n,x.bin_dir/n,h) for n,h in zip(('aomdec','dav1d'),x.decoder_sha256)],x.out);print(json.dumps(dict(target=r['target_bps'],rate=r['rate'],error=r['feedback_error_pct'],sse=r['quality']['all_samples']['sse'],wall_ms=r['wall_ms']),sort_keys=True))
