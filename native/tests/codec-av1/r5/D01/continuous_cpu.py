"""D01 prepared consumer of C02's native closed-GOP CPU path.
Only a correctness/continuity witness; no B00 timing or product authority.
"""
import argparse
import json
from pathlib import Path
from hashlib import sha256
import os
import sys
from stream_output import StreamOutput, need


def run(a):
    need(2 <= a.frames <= 36000 and len(os.sched_getaffinity(0)) == 1, 'bounded CPU scope')
    sys.path.insert(0,str(a.repo/'research/g06i'))
    sys.path.insert(0,str(a.repo/'native/modules/codec-av1/semantic/long_gop'))
    from encode_cli import NativeCPU, build
    from codec_aligned import codec
    from adaptive_partition import encode_frame
    from rolling_refs import RollingReferences, selected_header
    import deblock
    g=(640,384); f=368640; q=208; lr=8
    need(a.input.stat().st_size == a.frames*f, 'source extent')
    levels=deblock.config(32,24,2); cdef=(4,8,2,6,1)
    lib,_,_=build(a.build,False,False)
    seq,_=codec.prior.seq(g,True,True)
    kh,_=codec.prior.header(q,levels,cdef,lr,False)
    chain=RollingReferences(max_gop=12)
    sink=StreamOutput(a.out,width=g[0],height=g[1],fps=30,frames=a.frames)
    try:
        with a.input.open('rb') as source, (a.out/'references.jsonl').open('x') as evidence:
            previous=None; raw=source.read(f); future=source.read(f)
            for i in range(a.frames):
                plan=chain.begin(i,raw,previous,future or None)
                native=NativeCPU(lib,g,max_frames=4,qindex=q)
                if plan.key:
                    tile,y,l=encode_frame(raw,0,native,g,restoration=lr); hdr=kh
                else:
                    reference=chain.get(i,plan.generation)
                    tile,y,l=encode_frame(raw,1,native,g,reference=reference,rd_zero=True,restoration=lr)
                    need(l['reference_sha256']==sha256(reference).hexdigest(),'selected reference identity')
                    hdr,_=selected_header(plan,q,levels,cdef,lr)
                y=native.deblock(y,g,[b['split'] for b in l['blocks']],32,24,2,l.get('tx_splits'),l.get('tx_grid'))
                pre_cdef=y
                y=native.cdef(y,g,l['skip_grid'],cdef)
                y=native.restoration(y,g,lr,pre_cdef)
                packet=codec.prior.obu(2,b'')+(seq if i==0 else b'')+hdr+tile
                need(len(y)==f and 0<len(packet)<=12500,'packet and reconstruction extent')
                slots=chain.publish_selected(plan,y)
                sink.append_committed(i,packet,y,plan.key)
                evidence.write(json.dumps(dict(index=i,key=plan.key,generation=chain.generation,
                    selected_slot=plan.selected_slot,selected_index=plan.selected_index,refresh_slot=plan.refresh_slot,
                    reference_sha256=sha256(plan.reference).hexdigest() if plan.reference is not None else None,
                    slots=slots,recon_sha256=sha256(y).hexdigest()))+'\n')
                previous=raw; raw=future; future=source.read(f)
            need(not raw and not future and chain.next_index==a.frames,'source/commit extent')
            evidence.flush(); os.fsync(evidence.fileno())
        return sink.seal(timeout=a.timeout)
    except BaseException:
        chain.abort(); sink.abort(); raise


if __name__=='__main__':
    p=argparse.ArgumentParser()
    for n in ('repo','input','out','build'): p.add_argument('--'+n,type=Path,required=True)
    p.add_argument('--frames',type=int,required=True)
    p.add_argument('--timeout',type=int,default=3600)
    print(json.dumps(run(p.parse_args())))
