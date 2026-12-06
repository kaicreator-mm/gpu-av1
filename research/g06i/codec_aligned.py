"""Bounded aligned-HD and extended sequence codec. No crop/1080 claim."""
import struct,sys
from fractions import Fraction as Q
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent/"g06h"/"h04"),str(HERE.parent/"g06h"/"h03")]
import codec640 as base
from motion_wire import MotionEncoder
from backend import NativeCPU
codec=base.codec

PROFILES={(640,384):(10454400,3000000,Q(5,2),8),(1920,1088):(77856768,12000000,Q(22,5),4),(1920,1080):(77856768,12000000,Q(22,5),4)}
def need(x,m):
    if not x:raise ValueError(m)
def timing(geometry,packets,related,keys):
    w,h=geometry;decode,bitrate,ratio,max_frames=PROFILES[geometry]
    T=Q(w*h,decode);packet_cap=bitrate//240
    need(1<=len(packets)<=max_frames and len(packets)==len(related)==len(keys),"group")
    bits=sum(len(p)*8 for p in packets)
    need(bits<=max_frames*packet_cap*8 and bits<=bitrate,"group/CPB conservative cap")
    arrival=Q(0);rows=[];slots=[None]*8;pool=0
    for i,(p,rel,key) in enumerate(zip(packets,related,keys)):
        need(len(p)<=packet_cap,"packet cap")
        need(rel>128 and Q(w*h*15//8,rel-128)>=ratio,"compression ratio")
        removal=Q(7,9)+i*T;end=removal+T;presentation=Q(7,9)+T+Q(i,30)
        arrival=max(arrival,removal-1)+Q(len(p)*8,bitrate)
        need(arrival<=removal and end<=presentation,"decode timing")
        active={x for x in slots if x is not None}
        active.update(r["index"] for r in rows if Q(r["presentation"])>=removal)
        pool=max(pool,len(active)+1);need(pool<=10,"decoder pool")
        if key:slots=[i]*8
        else:slots[0]=i
        rows.append(dict(index=i,packet_bytes=len(p),arrival=str(arrival),removal=str(removal),
                         presentation=str(presentation),slots=slots[:]))
    return dict(peak_pool=pool,peak_buffer_bits=bits,max_decode_rate=decode,display_rate=w*h*30,frames=rows)
def edge_pad(raw,geometry):
    w,h=geometry
    need(geometry==(1920,1080) and len(raw)==w*h*3//2,"1080 padding input")
    out=[];off=0
    for s in (1,2,2):
        pw,ph=w//s,h//s;plane=raw[off:off+pw*ph];off+=pw*ph
        out.append(plane+plane[-pw:]*(8//s))
    return b"".join(out)
def visible_pixels(raw):
    need(len(raw)==1920*1088*3//2,"1080 reconstruction shape")
    off=0;out=[]
    for s in (1,2,2):
        pw,ph=1920//s,1088//s
        out.append(raw[off:off+pw*(1080//s)]);off+=pw*ph
    return b"".join(out)
def encode(raw,keys,native,motion,visible_geometry=None,directional=False,adaptive=False,adaptive_inter=False,deblock_level=0,deblock_chroma=0,deblock_sharpness=0,partition_motion=False,tx_select=False,cdef_params=None,restoration=None,intra_tx=False):
    geometry=visible_geometry or native.geometry
    need(geometry in PROFILES and (native.geometry==geometry or (geometry==(1920,1080) and native.geometry==(1920,1088))),"geometry")
    internal=native.geometry;edge=geometry==(1920,1080)
    import deblock
    levels=deblock.config(deblock_level,deblock_chroma,deblock_sharpness)
    need(not adaptive or (not directional and (not edge or not intra_tx)),"adaptive key partition requires DC intra; native edge TX not admitted")
    need(not adaptive_inter or ((not motion.half or partition_motion) and motion.search_provider is None and (not edge or (not partition_motion and not tx_select and not deblock_level))),"adaptive inter requires CPU GLOBALMV or admitted aligned motion/TX")
    need(not partition_motion or adaptive_inter,"partition motion requires adaptive inter")
    need(not intra_tx or adaptive,"intra TX requires adaptive key")
    need(not tx_select or adaptive_inter,"TX select requires adaptive inter")
    need(tx_select in (False,True,2),"TX select profile")
    from cdef import mode as cdef_config
    cdef_params=cdef_config(cdef_params)
    need(cdef_params is None or (adaptive and adaptive_inter and not edge),"CDEF requires aligned adaptive key/inter")
    from restoration_wire import config as lr_config
    restoration=lr_config(restoration)
    need(restoration is None or (adaptive and adaptive_inter and not edge),"Wiener requires aligned adaptive key/inter")
    w,h=geometry;frame=w*h*3//2;max_frames=PROFILES[geometry][3]
    need(type(raw) is bytes and len(raw)%frame==0 and 2<=len(raw)//frame<=max_frames,"frame count")
    n=len(raw)//frame
    need(type(keys) is tuple and keys and keys[0]==0 and all(type(k) is int and 0<=k<n for k in keys)
        and list(keys)==sorted(set(keys)) and n<=native.max_frames,"key schedule/native frame bound")
    seq,_=codec.prior.seq(geometry,cdef_params is not None,restoration is not None)
    fixed=None if cdef_params=="auto" else cdef_params
    kh,_=codec.prior.header(native.qindex,levels,fixed,restoration,intra_tx);ih,_=codec.inter.inter_header(native.qindex,levels,tx_select,fixed,restoration)
    chain=codec.inter.ReferenceChain(internal)
    packets=[];related=[];key_flags=[];recon=[];frames=[]
    for i in range(n):
        src=raw[i*frame:(i+1)*frame];key=i in keys
        if edge:src=edge_pad(src,geometry)
        reference=None if key else chain.get(i,chain.generation)
        provider=getattr(motion,"search_provider",None)
        motion_begin=getattr(provider,"begin_codec_frame",None)
        if motion_begin:motion_begin(i,key,reference)
        begin=getattr(native,"begin_frame",None)
        if begin:begin(i,key,reference)
        stage=getattr(native,"stage_source",None)
        if stage:stage(i,src)
        if key:
            if adaptive:
                from adaptive_partition import encode_frame
                tile,y,l=encode_frame(src,i,native,internal,restoration=restoration,intra_tx=intra_tx,visible_height=1080 if edge else None)
            else:tile,y,l=codec.ac.encode_frame(src,i,native,internal,1080 if edge else None,motion if directional else None)
            header=kh
        else:
            if adaptive_inter:
                from adaptive_partition import encode_frame
                tile,y,l=encode_frame(src,i,native,internal,reference,motion.rd_zero,partition_motion,motion.radius,motion.half,tx_select,restoration,visible_height=1080 if edge else None)
            else:tile,y,l=motion.frame(src,reference,i,native,1080 if edge else None)
            header=ih
        # Only fixed, dependency-ready filters participate in one chain.
        # Auto portfolios retain the independent host-visible operations.
        stages=tuple(name for name,enabled in (("deblock",bool(deblock_level)),("cdef",cdef_params is not None),("restoration",restoration is not None)) if enabled)
        start_chain=getattr(native,"begin_filter_chain",None)
        chain_active=bool(start_chain and not edge and len(stages)>=2 and cdef_params!="auto" and restoration not in ("auto","switchable") and start_chain(i,y,geometry,stages))
        if deblock_level:
            splits=[b["split"] for b in l["blocks"]] if (key and adaptive) or (not key and adaptive_inter) else None
            visible=visible_pixels(y) if edge else y
            before=codec.inter.sha(visible)
            visible=native.deblock(visible,geometry,splits,deblock_level,deblock_chroma,deblock_sharpness,l.get("tx_splits"),l.get("tx_grid"))
            y=edge_pad(visible,geometry) if edge else visible
            l["deblock"]=dict(levels=levels,pre_filter_sha256=before,post_filter_sha256=codec.inter.sha(visible),
                reference_sha256=codec.inter.sha(y))
        pre_cdef=y if restoration is not None else None
        if cdef_params is not None:
            before=codec.inter.sha(y)
            if cdef_params=="auto":
                from cdef import select
                selected,y,options=select(native,src,y,geometry,l["skip_grid"])
                header=(codec.prior.header(native.qindex,levels,selected,restoration,intra_tx) if key else codec.inter.inter_header(native.qindex,levels,tx_select,selected,restoration))[0]
            else:
                selected=cdef_params;options=None
                y=native.cdef(y,geometry,l["skip_grid"],selected)
            l["cdef"]=dict(params=selected,**({"candidates":options} if options is not None else {}),pre_filter_sha256=before,post_filter_sha256=codec.inter.sha(y),
                reference_sha256=codec.inter.sha(y),active_cells=sum(not b for b in l["skip_grid"]))
        if restoration is not None:
            before=codec.inter.sha(y)
            extra={}
            if restoration in ("auto","switchable"):
                from restoration import select
                from adaptive_partition import finish_restoration
                y,choices,audit=select(native,src,y,geometry,pre_cdef,restoration)
                tile,l["tile"]=finish_restoration(l["tile"],choices,geometry,i,not key,partition_motion and not key,tx_select if not key else False,restoration,intra_tx and key)
                extra=dict(units=choices,rd=audit)
            else:y=native.restoration(y,geometry,restoration,pre_cdef)
            l["restoration"]=dict(tap=restoration,**extra,pre_filter_sha256=before,post_filter_sha256=codec.inter.sha(y),
                reference_sha256=codec.inter.sha(y))
        if chain_active:native.finish_filter_chain(i,y)
        shown=visible_pixels(y) if edge else y
        if edge:y=edge_pad(shown,geometry)
        packet=codec.prior.obu(2,b"")+(seq if i==0 else b"")+header+tile
        timing(geometry,packets+[packet],related+[len(header)+len(tile)],key_flags+[key])
        slots=chain.publish(i,key,y)
        publish=getattr(native,"publish_frame",None)
        if publish:publish(i,y)
        motion_publish=getattr(provider,"publish_codec_frame",None)
        if motion_publish:motion_publish(i,y)
        # Full candidate rows were validated by the existing entropy replay; retain
        # actual selected blocks and compact entropy metadata, not every symbol.
        l["tile"].pop("symbols")
        frames.append(dict(l,index=i,key=key,slots=slots,generation=chain.generation,recon_sha256=codec.inter.sha(y)))
        packets.append(packet);related.append(len(header)+len(tile));key_flags.append(key);recon.append(shown)
    ivf=struct.pack("<4sHH4sHHIIII",b"DKIF",0,32,b"AV01",w,h,30,1,n,0)
    for i,p in enumerate(packets):ivf+=struct.pack("<IQ",len(p),i)+p
    return ivf,b"".join(recon),dict(frames=frames,level=timing(geometry,packets,related,key_flags))
