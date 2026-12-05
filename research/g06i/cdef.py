"""AV1 8-bit 4:2:0 CDEF, one strength set, aligned single tile.

Input is the immutable post-deblock frame. Skip cells are prediction
skip flags, not individual all-zero coefficient flags.
"""
DIR=(((1,-1),(2,-2)),((1,0),(2,-1)),((1,0),(2,0)),((1,0),(2,1)),
     ((1,1),(2,2)),((0,1),(1,2)),((0,1),(0,2)),((0,1),(-1,2)))
def need(v,msg):
    if not v:raise ValueError(msg)
def config(params):
    if params is None:return None
    need(len(params)==5 and all(type(x) is int for x in params),"CDEF parameters")
    d,p,s,u,v=params
    need(3<=d<=6 and 0<=p<=15 and 0<=u<=15 and s in (0,1,2,4) and v in (0,1,2,4),"CDEF parameter range")
    return tuple(params)
def direction(block):
    need(len(block)==64,"CDEF direction block")
    sums=[[0]*15 for _ in range(8)];counts=[[0]*15 for _ in range(8)]
    for i in range(8):
        for j in range(8):
            keys=(i+j,i+j//2,i,3+i-j//2,7+i-j,3-i//2+j,j,i//2+j)
            for d,k in enumerate(keys):
                sums[d][k]+=block[8*i+j]-128;counts[d][k]+=1
    cost=[sum(s*s*(840//n) for s,n in zip(a,b) if n) for a,b in zip(sums,counts)]
    d=max(range(8),key=cost.__getitem__)
    return d,(cost[d]-cost[(d+4)%8])>>10
def adjust(strength,var):
    return (strength*(4+min(12,max(0,(var>>6).bit_length()-1)))+8)>>4 if var else 0
def constrain(delta,strength,damping):
    if not strength:return 0
    mag=abs(delta)
    v=min(mag,max(0,strength-(mag>>max(0,damping-(strength.bit_length()-1)))))
    return -v if delta<0 else v
def filter_pixel(src,w,h,x,y,d,pri,sec,damping):
    center=src[y*w+x];total=0;lo=hi=center
    for direction,strength,taps in ((d,pri,(3,3) if pri&1 else (4,2)),((d+2)%8,sec,(2,1)),((d-2)%8,sec,(2,1))):
        if not strength:continue
        for (dx,dy),tap in zip(DIR[direction],taps):
            for sign in (-1,1):
                xx=x+sign*dx;yy=y+sign*dy
                if 0<=xx<w and 0<=yy<h:
                    v=src[yy*w+xx];lo=min(lo,v);hi=max(hi,v)
                    total+=tap*constrain(v-center,strength,damping)
    val=center+((8+total-int(total<0))>>4)
    return max(lo,min(hi,val)) if pri and sec else val
def validate(raw,geometry,skip,params):
    params=config(params);w,h=geometry
    need(geometry in ((192,256),(640,384),(1920,1088)) and type(raw) is bytes and len(raw)==w*h*3//2,"CDEF frame")
    need(len(skip)==(w//32)*(h//32) and all(type(v) is bool for v in skip),"CDEF skip map")
    return params
def apply(raw,geometry,skip,params):
    d,p,s,u,v=validate(raw,geometry,skip,params)
    if not (p or s or u or v):return raw
    w,h=geometry;planes=(raw[:w*h],raw[w*h:w*h*5//4],raw[w*h*5//4:]);out=[bytearray(a) for a in planes]
    for y in range(0,h,8):
        for x in range(0,w,8):
            if skip[(y//32)*(w//32)+x//32]:continue
            block=[a for i in range(8) for a in planes[0][(y+i)*w+x:(y+i)*w+x+8]]
            direction0,var=direction(block)
            for k,(pri,sec) in enumerate(((p,s),(u,v),(u,v))):
                if not (pri or sec):continue
                scale=1 if not k else 2;pw,ph=w//scale,h//scale;n=8//scale
                direction1=direction0 if pri else 0
                pri=pri if k else adjust(pri,var)
                for yy in range(y//scale,y//scale+n):
                    for xx in range(x//scale,x//scale+n):
                        out[k][yy*pw+xx]=filter_pixel(planes[k],pw,ph,xx,yy,direction1,pri,sec,d-int(k!=0))
    return b"".join(out)

# Bounded frame-level portfolio. Every choice uses exactly the same 16
# frame-header bits and zero per-SB index bits (cdef_bits=0).
PORTFOLIO=((3,0,0,0,0),(4,4,1,3,1),(4,8,2,6,1),(5,12,2,9,2),(6,15,4,12,2))
def mode(params):
    return "auto" if params=="auto" else config(params)

def select(native,source,recon,geometry,skip):
    """Select by actual post-filter YUV SSE, with no-op winning ties."""
    need(type(source) is bytes and len(source)==len(recon),"CDEF selection source")
    validate(recon,geometry,skip,PORTFOLIO[0])
    best=None;rows=[]
    for i,params in enumerate(PORTFOLIO):
        result=recon if i==0 else native.cdef(recon,geometry,skip,params)
        error=sum((a-b)**2 for a,b in zip(source,result))
        rows.append(dict(params=params,sse=error))
        if best is None or error<best[0]:best=(error,i,result)
        if i==0 and (error==0 or all(skip)):break
    return PORTFOLIO[best[1]],best[2],rows
