"""Three predeclared CPU-only Q8 key hypotheses; not a formal encoding arm."""
import argparse,json,os,math
from hashlib import sha256
from pathlib import Path
from time import monotonic_ns
from types import SimpleNamespace
from schedule_portfolio import need,digest
from stream_output import StreamOutput,digest_file
from wide_pair import pin_files
from wide_gop import FRAME,WIDTH,HEIGHT,FPS
from wide_reference import INTERNAL,VISIBLE
from wide_persistent import Timing,PACKET_CAP
from wide_quantizer import adapter,private_module
from persistent_cost import cost_scope
from persistent_entropy import entropy_scope
SCALES=(1,16,64)

def main():
    p=argparse.ArgumentParser()
    for k in ('manifest','out'):p.add_argument('--'+k,type=Path,required=True)
    a=p.parse_args()
    need(os.sched_getaffinity(0)=={3} and os.environ.get('CUDA_VISIBLE_DEVICES')=='','CPU-only diagnostic envelope')
    c=json.loads(a.manifest.read_text());paths=pin_files(c['assets']);src=Path(c['source'])
    need(c['qindex']==208 and c['provenance']=='owner_supplied_nonholdout' and digest_file(src)==c['normalized_sha256'] and src.stat().st_size==c['frames']*FRAME,'source identity')
    with src.open('rb') as f:raw=f.read(FRAME)
    need(len(raw)==FRAME,'source first frame')
    import encode_cli
    from persistent_anchor import anchor_scope
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels,codec
    from rolling_refs import selected_header
    here=Path(__file__).resolve().parent
    path=next((d/'research/g06f/f01/adaptive_partition.py' for d in (here,*here.parents) if (d/'research/g06f/f01/adaptive_partition.py').is_file()),None)
    need(path is not None,'selected partition source')
    ap=private_module(SimpleNamespace(__file__=str(path)),'d01_q8_key_partition')
    Native,prior,_,encoder=adapter(8,NativeCPU,codec.prior,selected_header,ap.encode_frame)
    a.out.mkdir(mode=0o700)
    results=[]
    for scale in SCALES:
        native=Native(paths['native'],INTERNAL,max_frames=4,qindex=8,lane_cpu=3)
        native.d01_byte_pixels=True
        # CPU-only legacy descriptor ABI expects list pixels; normalize
        # only at this diagnostic boundary, leaving GPU route untouched.
        old_candidates=native.candidates
        native.candidates=lambda descriptors:old_candidates([dict(d,prediction=list(d['prediction'])) for d in descriptors])
        need(native.hw_projection_variant.id=='cpu.avx2.project_ac','CPU projection pin')
        base=native.rd_lambda;native.rd_lambda=base*scale
        start=monotonic_ns()
        with anchor_scope(True,native,encoder) as anchor,cost_scope(c['cost_pin'],encoder) as cost,entropy_scope(c['entropy_pin'],encoder) as entropy:
            tile,recon,ledger=encoder(edge_pad(raw,VISIBLE),0,native,INTERNAL,visible_height=HEIGHT)
            ca=anchor.finish();cc=cost.finish();ce=entropy.finish(1)
        seq,_=prior.seq(VISIBLE,False,False);header,_=prior.header(8,(0,0,0,0,0),None,None,False)
        packet=prior.obu(2,b'')+seq+header+tile;shown=visible_pixels(recon)
        sse=sum((x-y)**2 for x,y in zip(raw,shown))
        result=dict(scale=scale,qindex=8,rd_lambda=native.rd_lambda,packet_bytes=len(packet),cap=PACKET_CAP,
          packet_sha256=sha256(packet).hexdigest(),recon_sha256=sha256(shown).hexdigest(),sse=sse,
          psnr_yuv=10*math.log10(FRAME*65025/sse) if sse else None,block_ledger_sha256=digest(ledger['blocks']),
          elapsed_ns=monotonic_ns()-start,native_anchor=ca,native_cost=cc,native_entropy=ce,dual_decoder_exact=False)
        try:proof=Timing().admit(0,packet,len(header)+len(tile))
        except ValueError as e:result.update(status='HOLD_PACKET_OR_TIMING',reason=str(e))
        else:
            sink=StreamOutput(a.out/f'scale-{scale}',width=WIDTH,height=HEIGHT,fps=FPS,frames=1,packet_cap=PACKET_CAP,
                              context=dict(scope='CPU Q8 key-only; not full GOP',scale=scale,formal_authority=False))
            sink.append_committed(0,packet,shown,True,evidence=dict(timing=proof))
            r=sink.seal(ffmpeg=str(paths['ffmpeg']),ffprobe=str(paths['ffprobe']),timeout=30)
            result.update(status='KEY_ONLY_PASS',dual_decoder_exact=r['dual_decoder_exact'],ivf_sha256=r['ivf_sha256'])
        results.append(result);print(json.dumps({k:v for k,v in result.items() if not k.startswith('native_')},sort_keys=True),flush=True)
    pin_files(c['assets'])
    report=dict(scope='three predeclared CPU-only key diagnostics; no GOP or formal authority',source_sha256=c['source_sha256'],first_frame_sha256=sha256(raw).hexdigest(),manifest_sha256=digest_file(a.manifest),partition_sha256=digest_file(path),scales=list(SCALES),results=results,formal_authority=False)
    with (a.out/'report.json').open('x') as f:json.dump(report,f,sort_keys=True,allow_nan=False)
if __name__=='__main__':main()
