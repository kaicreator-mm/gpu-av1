"""Luma Wiener restoration, fixed kernels per frame, immutable stripe inputs."""
from restoration_wire import config,taps,kernel,is_yuv,is_sgr,SGR_SCALE
def validate(raw,geometry,tap):
    config(tap);w,h=geometry
    if tap is None or tap in ("auto","switchable") or geometry not in ((192,256),(640,384),(1920,1088)) or type(raw) is not bytes or len(raw)!=w*h*3//2:
        raise ValueError("Wiener frame")
def stripe_context(y,start,end,height):
    """(pre-CDEF?, source row), duplicating the outer deblocked row."""
    if y<start and start:return True,max(start-2,y)
    if y>=end and end<height:return True,min(end+1,y)
    return False,max(0,min(height-1,y))
def apply(raw,geometry,tap,pre_cdef=None):
    validate(raw,geometry,tap);w,h=geometry
    if type(tap) is not int:
        validate(pre_cdef,geometry,tap)
        if is_sgr(tap):return sgr_apply(raw,geometry,tap,pre_cdef)
        planes=[tap[i:i+6] for i in (0,6,12)] if is_yuv(tap) else [tap]
        out=bytearray(raw);off=0
        for p,coeff in enumerate(planes):
            scale=1 if p==0 else 2;pw,ph=w//scale,h//scale
            out[off:off+pw*ph]=apply_plane(raw[off:off+pw*ph],pre_cdef[off:off+pw*ph],pw,ph,coeff,scale)
            off+=pw*ph
        return bytes(out)
    out=bytearray(raw)
    for y in range(h):
        for x in range(w):
            i=y*w+x
            v=tap*(raw[y*w+max(0,x-1)]+raw[y*w+min(w-1,x+1)])+(128-2*tap)*raw[i]
            # AV1 8-bit two-pass Wiener rounding, even for identity V.
            mid=max(0,min(8191,(v+16384+4)>>3))
            out[i]=max(0,min(255,(mid-2048+8)>>4))
    return bytes(out)

def apply_plane(raw,pre_cdef,w,h,tap,scale):
    v,hk=map(kernel,taps(tap))
    out=bytearray(raw);start=0
    while start<h:
        end=min(h,(56 if start==0 else start*scale+64)//scale)
        temp=[]
        for yy in range(start-3,end+3):
            pre,row=stripe_context(yy,start,end,h)
            a=pre_cdef if pre else raw;base=row*w
            temp.append([max(0,min(8191,(sum(k*a[base+max(0,min(w-1,x+j-3))]
                for j,k in enumerate(hk))+16388)>>3)) for x in range(w)])
        for y in range(start,end):
            for x in range(w):
                total=sum(k*temp[y-start+j][x] for j,k in enumerate(v))
                out[y*w+x]=max(0,min(255,(total-262144+1024)>>11))
        start=end
    return bytes(out)

def regions(geometry):
    """Restoration unit coverage, vertically offset by 8 luma rows."""
    w,h=geometry
    for by in range(h//64):
        y0=max(0,by*64-8);y1=h if by==h//64-1 else (by+1)*64-8
        for bx in range(w//64):yield bx*64,y0,bx*64+64,y1

def compose(raw,geometry,choices,outputs):
    w,h=geometry;rects=list(regions(geometry))
    if len(choices)!=len(rects):raise ValueError("Wiener unit map length")
    out=bytearray(raw)
    for (x0,y0,x1,y1),choice in zip(rects,choices):
        if choice is None:continue
        a=outputs[choice]
        for y in range(y0,y1):out[y*w+x0:y*w+x1]=a[y*w+x0:y*w+x1]
    return bytes(out)

def select(native,source,raw,geometry,pre_cdef,mode="auto"):
    """Greedy causal unit RD using actual candidate pixels and exact
    reference-dependent literal counts + static binary CDF rate estimate.
    Every candidate uses immutable input; adjacent unit choices cannot
    alter its pixels. No temporal joint search.
    """
    import math
    from restoration_wire import palette,frame_refs,write_selected
    from copy import deepcopy
    PORTFOLIO=palette(mode)
    validate(raw,geometry,PORTFOLIO[1]);validate(pre_cdef,geometry,PORTFOLIO[1])
    if type(source) is not bytes or len(source)!=len(raw):raise ValueError("Wiener RD source")
    w,h=geometry
    outputs={None:raw};outputs.update((p,native.restoration(raw,geometry,p,pre_cdef)) for p in PORTFOLIO[1:])
    refs=frame_refs(mode);choices=[];audit=[]
    for x0,y0,x1,y1 in regions(geometry):
        rows=[]
        for p in PORTFOLIO:
            trial=deepcopy(refs);symbols=[]
            write_selected(lambda f,v,c:symbols.append((v,c)),trial,p,mode)
            bits=sum(-math.log2((c[v]-(c[v-1] if v else 0))/32768) for v,c in symbols)
            a=outputs[p]
            sse=sum((i-j)**2 for y in range(y0,y1) for i,j in zip(source[y*w+x0:y*w+x1],a[y*w+x0:y*w+x1]))
            rows.append((sse+native.rd_lambda*bits,sse,bits,trial,p))
        best=min(range(len(rows)),key=lambda i:(rows[i][0],i))
        _,_,_,refs,p=rows[best];choices.append(p)
        audit.append(dict(selected=best,candidates=[dict(sse=r[1],bits=r[2],rd=r[0]) for r in rows]))
    return compose(raw,geometry,choices,outputs),choices,audit

def apply_units(raw,geometry,choices,pre_cdef,mode="auto"):
    from restoration_wire import palette
    PORTFOLIO=palette(mode)
    if any(p not in PORTFOLIO for p in choices):raise ValueError("Wiener unit palette")
    validate(raw,geometry,PORTFOLIO[1]);validate(pre_cdef,geometry,PORTFOLIO[1])
    outputs={p:apply(raw,geometry,p,pre_cdef) for p in set(choices) if p is not None}
    return compose(raw,geometry,choices,outputs)

def sgr_ab(values,scale):
    n=len(values);total=sum(values);sq=sum(v*v for v in values)
    z=min(255,((n*sq-total*total)*scale+(1<<19))>>20)
    a=1 if z==0 else 256 if z==255 else (256*z+(z+1)//2)//(z+1)
    b=((256-a)*total*((4096+n//2)//n)+2048)>>12
    return a,b

def sgr_apply(raw,geometry,tap,pre_cdef):
    from restoration_wire import sgr_values,SGR_R1_SCALE,SGR_R2_SCALE
    ep,x0,x1=sgr_values(tap)
    w,h=geometry;out=bytearray(raw)
    xq0=x0 if SGR_R2_SCALE[ep] else 0
    xq1=128-xq0-x1 if SGR_R1_SCALE[ep] else 0
    start=0
    while start<h:
        end=min(h,56 if start==0 else start+64)
        padded=[]
        for y in range(start-3,end+3):
            pre,row=stripe_context(y,start,end,h)
            src=pre_cdef if pre else raw
            a=src[row*w:(row+1)*w]
            padded.append(a[:1]*3+a+a[-1:]*3)
        branches={}
        for r,scale in ((1,SGR_R1_SCALE[ep]),(2,SGR_R2_SCALE[ep])):
            if not scale:continue
            ab={}
            for y in range(-1,end-start+1,1 if r==1 else 2):
                ab[y]=[sgr_ab([padded[y+3+i][x+3+j] for i in range(-r,r+1) for j in range(-r,r+1)],scale) for x in range(-1,w+1)]
            branches[r]=ab
        for y in range(start,end):
            yy=y-start
            for x in range(w):
                u=raw[y*w+x];v=u<<11
                for r,ab in branches.items():
                    if r==1:
                        weights=[(dy,dx,3 if dy and dx else 4) for dy in (-1,0,1) for dx in (-1,0,1)];shift=9
                    elif yy%2:
                        weights=[(0,dx,6 if dx==0 else 5) for dx in (-1,0,1)];shift=8
                    else:
                        weights=[(dy,dx,6 if dx==0 else 5) for dy in (-1,1) for dx in (-1,0,1)];shift=9
                    a=b=0
                    for dy,dx,weight in weights:
                        av,bv=ab[yy+dy][x+dx+1];a+=weight*av;b+=weight*bv
                    f=(a*u+b+(1<<(shift-1)))>>shift
                    v+=(xq0 if r==2 else xq1)*(f-(u<<4))
                out[y*w+x]=max(0,min(255,(v+1024)>>11))
        start=end
    return bytes(out)
