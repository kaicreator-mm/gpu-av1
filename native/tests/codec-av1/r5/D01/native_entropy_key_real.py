"""One exact nonholdout key-picture CPU witness; not GPU or throughput proof."""
import argparse,json,struct
from pathlib import Path
from hashlib import sha256
from schedule_portfolio import need,digest
from stream_output import digest_file
from wide_pair import pin_files
from wide_gop import FRAME
from wide_reference import INTERNAL,VISIBLE
from persistent_entropy import entropy_scope
from persistent_coeff import coeff_scope
from persistent_cost import cost_scope

def main():
    p=argparse.ArgumentParser()
    for key in ('manifest','reference','library','out'):p.add_argument('--'+key,type=Path,required=True)
    p.add_argument("--coeff",type=Path)
    p.add_argument("--cost",type=Path)
    a=p.parse_args()
    import encode_cli
    from encode_cli import NativeCPU
    from codec_aligned import edge_pad,visible_pixels
    from adaptive_partition import encode_frame
    c=json.loads(a.manifest.read_text());src=Path(c['source'])
    need(c['qindex']==208 and c['provenance']=='owner_supplied_nonholdout' and digest_file(src)==c['normalized_sha256'],'actual source pin')
    paths=pin_files(c['assets']);pin=dict(path=str(a.library.resolve()),sha256=digest_file(a.library))
    with src.open('rb') as f:raw=f.read(FRAME)
    need(len(raw)==FRAME,'source frame')
    r=json.loads((a.reference/'report.json').read_text())
    need(r['dual_decoder_exact'] is True and r['context']['source_sha256']==c['normalized_sha256'] and digest_file(a.reference/'selected.ivf')==r['ivf_sha256'],'historical reference pin')
    with (a.reference/'frames.jsonl').open() as f:row=json.loads(f.readline())
    with (a.reference/'selected.ivf').open('rb') as f:
        f.read(32);n,pts=struct.unpack('<IQ',f.read(12));packet=f.read(n)
    need(pts==0 and sha256(packet).hexdigest()==row['packet_sha256'],'historical first packet')
    native=NativeCPU(paths['native'],INTERNAL,max_frames=4,qindex=208,lane_cpu=2)
    coeff_pin=None if a.coeff is None else dict(path=str(a.coeff.resolve()),sha256=digest_file(a.coeff))
    cost_pin=None if a.cost is None else dict(path=str(a.cost.resolve()),sha256=digest_file(a.cost))
    need(coeff_pin is None or cost_pin is None,"exclusive coefficient route")
    with cost_scope(cost_pin,encode_frame) as cost, coeff_scope(coeff_pin,encode_frame) as coeff, entropy_scope(pin,encode_frame) as e:
        tile,recon,ledger=encode_frame(edge_pad(raw,VISIBLE),0,native,INTERNAL,visible_height=1080)
        proof=e.finish(1);coeff_proof=coeff.finish() if coeff is not None else None;cost_proof=cost.finish() if cost is not None else None
    shown=visible_pixels(recon)
    need(packet.endswith(tile) and sha256(shown).hexdigest()==row['recon_sha256'],'actual key pixel/packet parity')
    worker=row['evidence'].get('worker_frame',row['evidence'])
    need(digest(ledger['blocks'])==worker['block_ledger_sha256'],'actual block ledger parity')
    with a.out.open('x') as f:json.dump(dict(native_entropy=proof,native_coeff=coeff_proof,native_cost=cost_proof,first_tile_sha256=sha256(tile).hexdigest(),recon_sha256=sha256(shown).hexdigest(),reference_packet_sha256=row['packet_sha256'],block_ledger_sha256=digest(ledger['blocks']),scope='CPU-only actual first key; historic GPU output parity'),f,sort_keys=True)
    print(a.out.read_text(),flush=True)
if __name__=='__main__':main()
