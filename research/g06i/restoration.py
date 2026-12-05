"""Luma Wiener restoration, fixed kernels per frame, immutable stripe inputs."""
from restoration_wire import config,taps,kernel,is_yuv
def validate(raw,geometry,tap):
    config(tap);w,h=geometry
    if tap is None or tap=="auto" or geometry not in ((192,256),(640,384),(1920,1088)) or type(raw) is not bytes or len(raw)!=w*h*3//2:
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

def select(native,source,raw,geometry,pre_cdef):
    """Greedy causal unit RD using actual candidate pixels and exact
    reference-dependent literal counts + static binary CDF rate estimate.
    Every candidate uses immutable input; adjacent unit choices cannot
    alter its pixels. No temporal joint search.
    """
    import math
    from restoration_wire import PORTFOLIO,initial,write_unit
    validate(raw,geometry,PORTFOLIO[1]);validate(pre_cdef,geometry,PORTFOLIO[1])
    if type(source) is not bytes or len(source)!=len(raw):raise ValueError("Wiener RD source")
    w,h=geometry
    outputs={None:raw};outputs.update((p,native.restoration(raw,geometry,p,pre_cdef)) for p in PORTFOLIO[1:])
    refs=initial();choices=[];audit=[]
    for x0,y0,x1,y1 in regions(geometry):
        rows=[]
        for p in PORTFOLIO:
            trial=[r[:] for r in refs];symbols=[]
            write_unit(lambda f,v,c:symbols.append((v,c)),trial,p)
            bits=sum(-math.log2((c[v]-(c[v-1] if v else 0))/32768) for v,c in symbols)
            a=outputs[p]
            sse=sum((i-j)**2 for y in range(y0,y1) for i,j in zip(source[y*w+x0:y*w+x1],a[y*w+x0:y*w+x1]))
            rows.append((sse+native.rd_lambda*bits,sse,bits,trial,p))
        best=min(range(len(rows)),key=lambda i:(rows[i][0],i))
        _,_,_,refs,p=rows[best];choices.append(p)
        audit.append(dict(selected=best,candidates=[dict(sse=r[1],bits=r[2],rd=r[0]) for r in rows]))
    return compose(raw,geometry,choices,outputs),choices,audit

def apply_units(raw,geometry,choices,pre_cdef):
    from restoration_wire import PORTFOLIO
    if any(p not in PORTFOLIO for p in choices):raise ValueError("Wiener unit palette")
    validate(raw,geometry,PORTFOLIO[1]);validate(pre_cdef,geometry,PORTFOLIO[1])
    outputs={p:apply(raw,geometry,p,pre_cdef) for p in set(choices) if p is not None}
    return compose(raw,geometry,choices,outputs)
