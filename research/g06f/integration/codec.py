#!/usr/bin/env python3
"""G06F bounded CPU-first combined codec (AC key, identity LAST DC inter)."""
import struct
import sys
import time
from pathlib import Path

HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/"f01"),str(HERE.parent/"f02")]
import ac_wire as ac
import inter_wire as inter
import dc_wire as dc
from dc_wire import prior

def encode(raw,keyframes=(0,),backend=None,native_cpu=None,inter_encoder=None):
    if inter_encoder is not None:
        inter.need(native_cpu is not None,"custom inter requires native CPU")
    if native_cpu is not None:
        inter.need(backend is None,"choose exactly one inter backend")
        backend=native_cpu
    start=time.monotonic()
    inter.need(type(raw) is bytes and len(raw)%inter.FRAME==0 and 2<=len(raw)//inter.FRAME<=4,"unsupported input")
    n=len(raw)//inter.FRAME
    inter.need(type(keyframes) in (tuple,list) and keyframes and keyframes[0]==0 and
        list(keyframes)==sorted(set(keyframes)) and all(type(i) is int and 0<=i<n for i in keyframes),"invalid key schedule")
    seq,sl=prior.seq();kh,khl=prior.header();ih,ihl=inter.inter_header()
    state=inter.ReferenceChain();packets=[];recon=[];related=[];tile_sizes=[];frames=[]
    phase={"key_cpu_ms":0.0,"inter_ms":0.0,"packet_reference_ms":0.0}
    for i in range(n):
        src=raw[i*inter.FRAME:(i+1)*inter.FRAME];key=i in keyframes
        t=time.monotonic()
        if key:
            tile,y,l=ac.encode_frame(src,i,native=native_cpu);h=kh
            phase["key_cpu_ms"]+=(time.monotonic()-t)*1000
        else:
            ref=state.get(i,state.generation)
            if inter_encoder is not None:
                tile,y,l=inter_encoder(src,ref,i,native_cpu)
            elif backend is None:
                tile,y,l=inter.inter_frame(src,ref,i)
            else:
                tile,y,l=inter.inter_frame(src,ref,i,backend=backend,
                    native_score=native_cpu.inter_score if native_cpu is not None else None)
            h=ih;phase["inter_ms"]+=(time.monotonic()-t)*1000
        t=time.monotonic()
        packet=prior.obu(2,b"")+(seq if i==0 else b"")+h+tile
        inter.need(len(packet)*8*30<=ac.MAX_BITRATE,"peak frame packet limit")
        related.append(len(h)+len(tile));tile_sizes.append(l["tile"]["payload_bytes"])
        # Check all accumulated packet constraints before publishing next reference.
        ac.level_envelope(packets+[packet],tile_sizes)
        # Check the actual packet's related-byte ratio, arrival and project
        # sequence-window bound before making this reconstruction usable as LAST.
        dc.timing(packets+[packet],related)
        packets.append(packet)
        slots=state.publish(i,key,y);recon.append(y)
        frames.append(dict(index=i,key=key,generation=state.generation,slots=slots,recon_sha256=inter.sha(y),**l))
        phase["packet_reference_ms"]+=(time.monotonic()-t)*1000
    level=ac.level_envelope(packets,tile_sizes)
    level["e02_timing_model"]=dc.timing(packets,related)
    for row,f in zip(level["e02_timing_model"]["frames"],frames):row["decoder_refs"]=f["slots"]
    ivf=struct.pack("<4sHH4sHHIIII",b"DKIF",0,32,b"AV01",inter.W,inter.H,30,1,n,0)
    for i,p in enumerate(packets):ivf+=struct.pack("<IQ",len(p),i)+p
    y=b"".join(recon)
    inter.need(len(ivf)<=ac.MAX_OUTPUT and len(y)<=ac.MAX_RAW,"output cap")
    phase["encode_ms"]=(time.monotonic()-start)*1000
    return ivf,y,dict(sequence=sl,key_header=khl,inter_header=ihl,frames=frames,level=level,
        input_sha256=inter.sha(raw),ivf_sha256=inter.sha(ivf),recon_sha256=inter.sha(y)),phase
