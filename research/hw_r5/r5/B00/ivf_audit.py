"""Strict AV1 IVF accounting; packet PTS is checked independently of decoder."""
import struct
from pathlib import Path
from fractions import Fraction

def require(x,m):
    if not x:raise ValueError(m)

def audit_ivf(path,*,w,h,fps,frames):
    p=Path(path);extent=p.stat().st_size
    payload=0;timestamps=[]
    with p.open("rb") as f:
        header=f.read(32);require(len(header)==32,"IVF header extent")
        magic,ver,hlen,fourcc,width,height,rate,scale,count,reserved=struct.unpack("<4sHH4sHHIIII",header)
        require((magic,ver,hlen,fourcc,width,height)==(b"DKIF",0,32,b"AV01",w,h),"IVF header")
        require(rate>0 and scale>0 and Fraction(scale,rate)==Fraction(1,fps),"IVF timebase")
        # FFmpeg may use 0 or 0xffffffff for an unknown header count; actual
        # count is authoritative. Do not permit a contradictory finite count.
        require(count in (0,0xffffffff,frames),"IVF declared frame count")
        while f.tell()<extent:
            hrd=f.read(12);require(len(hrd)==12,"truncated packet header")
            length,pts=struct.unpack("<IQ",hrd)
            require(length>0 and length<=extent-f.tell(),"packet extent")
            require(len(timestamps)<frames and pts==len(timestamps),"IVF PTS/order")
            timestamps.append(pts);payload+=length;f.seek(length,1)
        require(f.tell()==extent and len(timestamps)==frames,"IVF actual extent/count")
    require(extent==32+12*frames+payload,"IVF conservation")
    return {"payload_bytes":payload,"container_bytes":32+12*frames,"ivf_bytes":extent,"packet_count":len(timestamps),"first_pts":0,"last_pts":frames-1}
