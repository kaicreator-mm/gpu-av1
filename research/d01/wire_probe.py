"""Bounded IVF/OBU envelope diagnostic, not a decoder."""
import json, struct, hashlib, sys
from pathlib import Path
CAP=16*1024*1024

def need(ok, reason):
    if not ok: raise ValueError(reason)

def leb(data,p):
    v=0
    for i in range(8):
        need(p<len(data),'LEB_TRUNCATED')
        b=data[p];p+=1;v|=(b&127)<<(7*i)
        if not b&128:
            need(v<=0xffffffff,'LEB_OVERFLOW')
            return v,p
    raise ValueError('LEB_UNTERMINATED')

def obus(data):
    p=0;out=[]
    while p<len(data):
        start=p;b=data[p];p+=1;t=(b>>3)&15
        need(not b&0x81,'OBU_HEADER_BITS')
        need(t in (1,2,3,4,5,6,7,15),'OBU_TYPE_OUT_OF_SCOPE')
        need(not b&4,'OBU_EXTENSION_OUT_OF_SCOPE')
        need(b&2,'OBU_SIZE_REQUIRED')
        n,p=leb(data,p)
        need(n<=len(data)-p,'OBU_PAYLOAD_TRUNCATED')
        row=dict(offset=start,type=t,payload_bytes=n,header_bytes=p-start)
        if t==1:
            need(n>0,'SEQUENCE_EMPTY')
            x=data[p];row.update(profile=x>>5,still_picture=(x>>4)&1,reduced_still=(x>>3)&1)
            need(x&0xf8==0,'SEQUENCE_OUT_OF_SCOPE')
        if t==2: need(n==0,'DELIMITER_NONEMPTY')
        out.append(row);need(len(out)<=4096,'OBU_COUNT_CAP');p+=n
    need(bool(out),'EMPTY_PACKET')
    return out

def inspect(data):
    need(len(data)<=CAP,'FILE_CAP')
    need(len(data)>=32,'IVF_HEADER_TRUNCATED')
    magic,ver,hs,codec,w,h,rate,scale,count,_=struct.unpack_from('<4sHH4sHHIIII',data)
    need(magic==b'DKIF' and ver==0 and hs==32 and codec==b'AV01','IVF_HEADER_OUT_OF_SCOPE')
    need(w>0 and h>0 and rate>0 and scale>0 and 1<=count<=1024,'IVF_FIELDS_OUT_OF_SCOPE')
    p=32;frames=[]
    while p<len(data):
        need(len(data)-p>=12,'IVF_PACKET_HEADER_TRUNCATED')
        n,pts=struct.unpack_from('<IQ',data,p);p+=12
        need(n<=len(data)-p,'IVF_PACKET_TRUNCATED')
        need(not frames or pts>frames[-1]['pts'],'IVF_PTS_OUT_OF_SCOPE')
        frames.append(dict(pts=pts,packet_bytes=n,obus=obus(data[p:p+n])))
        need(len(frames)<=count,'IVF_COUNT_MISMATCH');p+=n
    need(len(frames)==count,'IVF_COUNT_MISMATCH')
    need(any(o['type']==1 for o in frames[0]['obus']),'INITIAL_SEQUENCE_REQUIRED')
    return dict(width=w,height=h,rate=rate,scale=scale,packets=frames,file_sha256=hashlib.sha256(data).hexdigest())

def main():
    with Path(sys.argv[1]).open('rb') as f: data=f.read(CAP+1)
    try: r=inspect(data)
    except ValueError as e:
        print(json.dumps(dict(status='REJECT',reason=str(e))));return 1
    print(json.dumps(dict(status='DIAGNOSTIC_OK',**r),sort_keys=True));return 0

if __name__=='__main__': raise SystemExit(main())
