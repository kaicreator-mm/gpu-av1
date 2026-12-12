"""Actual SM70 numerical witness; same source and fixed Q8 residual key."""
import argparse,json,os,random
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace
from hashlib import sha256
from schedule_portfolio import need
from stream_output import digest_file,StreamOutput
from expanded_score import kernel_source,score_scope,scan_tables
from expanded_residual import expanded_scope
from panel_host import exclusive,gpu_idle,cgroup,check_limits
from wide_pair import pin_files
from wide_gop import FRAME,WIDTH,HEIGHT,FPS
from wide_reference import INTERNAL,VISIBLE
from wide_persistent import Timing,PACKET_CAP
from wide_quantizer import adapter,private_module
from persistent_entropy import entropy_scope

def main():
    p=argparse.ArgumentParser()
    for k in ('manifest','spec','lib','cubin','out'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args();check_limits(cgroup(),cpus=(0,))
    c=json.loads(a.manifest.read_text());paths=pin_files(c['assets'])
    src=Path(c['source']);need(c['provenance']=='owner_supplied_nonholdout' and digest_file(src)==c['normalized_sha256'],'source pin')
    with src.open('rb') as f:raw=f.read(FRAME)
    import encode_cli
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels,codec
    from rolling_refs import selected_header
    from inverse_scalar import inverse
    root=Path(__file__).parent;ap=private_module(SimpleNamespace(__file__=str(root/'research/g06f/f01/adaptive_partition.py')),'expanded_gpu_partition')
    Native,prior,_,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
    native=Native(paths['native'],INTERNAL,max_frames=4,qindex=8,lane_cpu=0);native.rd_lambda*=128
    a.out.mkdir(mode=0o700);rng=random.Random(813);cases=0
    with exclusive():
        gpu_idle()
        with score_scope(a.cubin,a.spec) as score:
            for n,scan in scan_tables(a.spec).items():
                for i in range(16):
                    s=raw[i*4096:i*4096+n*n];pred=bytes([128])*(n*n);vectors=[]
                    for j in range(2):
                        v=[0]*min(n,32)**2;v[0]=rng.randrange(-1023,1024)
                        for k in range(1,32):v[scan[k]]=rng.randrange(-255,256)
                        vectors.append(v)
                    actual=score(n,s,pred,vectors,i)
                    for v,r in zip(vectors,actual):
                        ref=inverse(dict(size=n,qindex=8,ordinal=i,coeff=v,prediction=pred))
                        need(r['status']==ref['status'],'scalar status mismatch')
                        if r['status']=='OK':
                            need(r['recon']==ref['recon'] and r['sse']==sum((x-y)**2 for x,y in zip(s,ref['recon'])),'scalar reconstruction/SSE mismatch')
                        else:need(r==ref,'scalar failure mismatch')
                        cases+=1
            test=score.finish()
            with expanded_scope(native,encoder,a.spec,a.lib,32,255) as projection,entropy_scope(c['entropy_pin'],encoder) as entropy,patch.object(native,'score_candidates',score,create=True):
                tile,recon,ledger=encoder(edge_pad(raw,VISIBLE),0,native,INTERNAL,visible_height=HEIGHT);ce=entropy.finish(1)
            stats=score.finish()
        gpu_idle()
    seq,_=prior.seq(VISIBLE,False,False);header,_=prior.header(8,(0,0,0,0,0),None,None,False)
    packet=prior.obu(2,b'')+seq+header+tile;shown=visible_pixels(recon);proof=Timing().admit(0,packet,len(header)+len(tile))
    need(sha256(packet).hexdigest()=='8ba8d57a838269068186169b1d02fe9f135ce497548c4db4a01345181ffd00a6' and sha256(shown).hexdigest()=='e6134bf11ac5660998c215bd3aaeb06552117c8623a0cf3d535c36b84c9293c0','historical CPU key parity')
    sink=StreamOutput(a.out/'encoded',width=WIDTH,height=HEIGHT,fps=FPS,frames=1,packet_cap=PACKET_CAP,context=dict(scope='expanded32 GPU key-only',formal_authority=False))
    sink.append_committed(0,packet,shown,True,evidence=dict(timing=proof))
    r=sink.seal(ffmpeg=str(paths['ffmpeg']),ffprobe=str(paths['ffprobe']),timeout=30)
    report=dict(scope='expanded32 numeric and key-only GPU witness',scalar_cases=cases,scalar_stats=test,total_gpu=stats,projection=projection,entropy=ce,packet_bytes=len(packet),ivf_sha256=r['ivf_sha256'],recon_sha256=r['recon_sha256'],dual_decoder_exact=r['dual_decoder_exact'],cubin_sha256=digest_file(a.cubin),manifest_sha256=digest_file(a.manifest),context_destroyed=True,formal_authority=False)
    with (a.out/'report.json').open('x') as f:json.dump(report,f,sort_keys=True)
    print(json.dumps(report,sort_keys=True),flush=True)
if __name__=='__main__':main()
