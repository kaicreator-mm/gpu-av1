"""H04 explicit 640x384 Level 2.1 CPU codec. No change to old default."""
import sys,struct
from pathlib import Path
from fractions import Fraction as Q
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE.parents[1]/"g06f"/"integration"))
import codec
sys.path[:0]=[str(HERE.parent/"h02"),str(HERE.parents[1]/"g06g"/"native")]
import inter_ac
from backend import NativeCPU
W,H=640,384
GEOMETRY=(W,H)
FRAME=W*H*3//2
T=Q(128,5445)
MAX_PACKET=12500
MAX_GROUP_BITS=400000
def need(x,m):
    if not x:raise ValueError(m)
def timing(packets,related,frames):
    need(1<=len(packets)<=4 and len(packets)==len(related)==len(frames),"group shape")
    bits=sum(len(p)*8 for p in packets)
    need(bits<=MAX_GROUP_BITS,"group cap")
    arrival=Q(0);rows=[];pool=0
    slots=[None]*8
    for i,(packet,rel,f) in enumerate(zip(packets,related,frames)):
        need(len(packet)<=MAX_PACKET,"packet cap")
        compressed=rel-128
        need(compressed>0 and Q(460800,compressed)>=Q(5,2),"compression ratio")
        removal=Q(7,9)+i*T;end=removal+T;presentation=Q(7,9)+T+Q(i,30)
        arrival=max(arrival,removal-1)+Q(len(packet)*8,3000000)
        need(arrival<=removal and end<=presentation,"arrival/decode timing")
        active={s for s in slots if s is not None}
        active.update(x["index"] for x in rows if Q(x["presentation"])>=removal)
        pool=max(pool,len(active)+1);need(pool<=4,"pool bound")
        if f["key"]:slots=[i]*8
        else:slots[0]=i
        rows.append(dict(index=i,packet_bytes=len(packet),related_bytes=rel,ratio=str(Q(460800,compressed)),
            arrival=str(arrival),removal=str(removal),decode_end=str(end),presentation=str(presentation),slots=slots[:]))
    return dict(level="2.1",peak_buffer_bits=bits,peak_pool=pool,display_rate=7372800,
        max_decode_rate=10454400,header_rate=str(1/T),frames=rows)

def encode(raw,keys,native,inter_encoder=None):
    need(type(raw) is bytes and len(raw)%FRAME==0 and 2<=len(raw)//FRAME<=4,"input geometry/count")
    n=len(raw)//FRAME
    need(type(keys) in (list,tuple) and keys and keys[0]==0 and all(type(i) is int and 0<=i<n for i in keys) and list(keys)==sorted(set(keys)),"key schedule")
    need(native.geometry==GEOMETRY,"explicit native geometry")
    prior=codec.prior
    seq,_=prior.seq(GEOMETRY);kh,_=prior.header();ih,_=codec.inter.inter_header()
    state=codec.inter.ReferenceChain(GEOMETRY);packets=[];related=[];recon=[];frames=[]
    for i in range(n):
        src=raw[i*FRAME:(i+1)*FRAME];key=i in keys
        if key:tile,y,l=codec.ac.encode_frame(src,i,native,GEOMETRY);header=kh
        else:
            ref=state.get(i,state.generation)
            tile,y,l=(inter_ac.frame(src,ref,i,native,GEOMETRY) if inter_encoder is None else inter_encoder(src,ref,i,native))
            header=ih
        packet=prior.obu(2,b"")+(seq if i==0 else b"")+header+tile
        # Bound actual packet/group and resource schedule before reference publication.
        need(len(packet)<=MAX_PACKET,"packet cap")
        f=dict(index=i,key=key,**l)
        timing(packets+[packet],related+[len(header)+len(tile)],frames+[f])
        slots=state.publish(i,key,y)
        frames.append(dict(f,slots=slots,generation=state.generation,recon_sha256=codec.inter.sha(y)))
        packets.append(packet);related.append(len(header)+len(tile));recon.append(y)
    ivf=struct.pack("<4sHH4sHHIIII",b"DKIF",0,32,b"AV01",W,H,30,1,n,0)
    for i,p in enumerate(packets):ivf+=struct.pack("<IQ",len(p),i)+p
    need(len(ivf)<=50080,"IVF cap")
    return ivf,b"".join(recon),dict(frames=frames,level=timing(packets,related,frames))
