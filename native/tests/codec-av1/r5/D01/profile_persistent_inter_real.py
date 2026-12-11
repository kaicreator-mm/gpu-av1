"""Bounded CPU-only real inter-picture hotspot witness, pinned history.
Not a formal timing arm; cProfile overhead intentionally retained.
"""
import argparse,cProfile,pstats,json,subprocess
from pathlib import Path
from hashlib import sha256
from schedule_portfolio import need,digest
from stream_output import digest_file
from wide_pair import pin_files
from wide_gop import FRAME
from wide_reference import INTERNAL,VISIBLE
from persistent_entropy import entropy_scope
from persistent_cost import cost_scope
def main():
    p=argparse.ArgumentParser()
    for k in ('manifest','reference','entropy','cost','out'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args()
    import encode_cli
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels
    from adaptive_partition import encode_frame
    c=json.loads(a.manifest.read_text());src=Path(c['source']);paths=pin_files(c['assets'])
    need(c['qindex']==208 and c['provenance']=='owner_supplied_nonholdout' and digest_file(src)==c['normalized_sha256'],'source pin')
    d=json.loads((a.reference/'report.json').read_text());ivf=a.reference/'selected.ivf'
    need(d['dual_decoder_exact'] and digest_file(ivf)==d['ivf_sha256'] and d['context']['source_sha256']==c['normalized_sha256'],'reference pin')
    with (a.reference/'frames.jsonl').open() as f:rows=[json.loads(next(f)) for _ in range(2)]
    need(rows[1]['evidence']['worker_frame']['selected_index']==0,'first inter reference index')
    ref=subprocess.check_output([str(paths['ffmpeg']),'-nostdin','-v','error','-threads','1','-i',str(ivf),'-frames:v','1','-pix_fmt','yuv420p','-f','rawvideo','pipe:1'],timeout=30)
    need(len(ref)==FRAME and sha256(ref).hexdigest()==rows[0]['recon_sha256'],'historical first reconstruction')
    with src.open('rb') as f:f.seek(FRAME);raw=f.read(FRAME)
    need(len(raw)==FRAME,'second source frame')
    def pin(p):return dict(path=str(p.resolve()),sha256=digest_file(p))
    native=NativeCPU(paths['native'],INTERNAL,max_frames=4,qindex=208,lane_cpu=2)
    prof=cProfile.Profile()
    with cost_scope(pin(a.cost),encode_frame) as cost,entropy_scope(pin(a.entropy),encode_frame) as entropy:
        prof.enable()
        try:tile,recon,ledger=encode_frame(edge_pad(raw,VISIBLE),1,native,INTERNAL,reference=edge_pad(ref,VISIBLE),rd_zero=True,partition_motion=True,radius=16,half=True,visible_height=1080)
        finally:prof.disable()
        cp=cost.finish();ep=entropy.finish(1)
    need(sha256(visible_pixels(recon)).hexdigest()==rows[1]['recon_sha256'] and digest(ledger['blocks'])==rows[1]['evidence']['worker_frame']['block_ledger_sha256'],'historical inter exact')
    s=pstats.Stats(prof)
    top=[dict(file=Path(k[0]).name,line=k[1],function=k[2],calls=v[1],self_s=v[2],cumulative_s=v[3]) for k,v in sorted(s.stats.items(),key=lambda kv:-kv[1][2])[:25]]
    result=dict(scope='one real CPU inter frame; instrumented; no GPU speed inference',source_sha256=c['normalized_sha256'],reference_sha256=rows[0]['recon_sha256'],recon_sha256=rows[1]['recon_sha256'],block_ledger_sha256=digest(ledger['blocks']),native_cost=cp,native_entropy=ep,profile_seconds=s.total_tt,hotspots=top)
    with a.out.open('x') as f:json.dump(result,f,sort_keys=True)
    print(json.dumps(result,sort_keys=True),flush=True)
if __name__=='__main__':main()
