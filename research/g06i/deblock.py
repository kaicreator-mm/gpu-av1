"""Restricted AV1 deblocking (8-bit 420, no segment/ref/mode deltas).

Spec 4f2ff415, section 7.14. Independent luma TX32 inside a non-skipped
64 prediction block adds luma-only boundaries; chroma stays TX32.
"""
def need(ok,msg):
    if not ok:raise ValueError(msg)
def config(level=0,chroma=0,sharpness=0):
    need(type(level) is int and 0<=level<=63 and type(chroma) is int and 0<=chroma<=63 and type(sharpness) is int and 0<=sharpness<=7,"filter parameters")
    need(level or not chroma,"chroma requires luma filter")
    return level,level,chroma,chroma,sharpness

def thresholds(level,sharpness):
    limit=max(1,level>>(2 if sharpness>4 else 1 if sharpness else 0))
    if sharpness:limit=min(9-sharpness,limit)
    return limit,2*(level+2)+limit,level>>4

def sample_filter(a,center,step,chroma,level,sharpness):
    limit,blimit,thresh=thresholds(level,sharpness)
    n=3 if chroma else 4
    p=[a[center-(j+1)*step] for j in range(n)]
    q=[a[center+j*step] for j in range(n)]
    if 2*abs(p[0]-q[0])+abs(p[1]-q[1])//2>blimit:return
    if any(abs(v[j]-v[j-1])>limit for v in (p,q) for j in range(1,n)):return
    flat=all(abs(v[j]-v[0])<=1 for v in (p,q) for j in range(1,n))
    if flat:
        if chroma:k,k2,shift=2,1,3
        elif all(abs(a[center-j*step]-p[0])<=1 and abs(a[center+(j-1)*step]-q[0])<=1 for j in (5,6,7)):k,k2,shift=6,1,4
        else:k,k2,shift=3,0,3
        vals=[(sum(a[center+max(-k-1,min(k,i+j))*step]*(2 if abs(j)<=k2 else 1) for j in range(-k,k+1))+(1<<(shift-1)))>>shift for i in range(-k,k)]
        for i,v in enumerate(vals,-k):a[center+i*step]=v
    else:
        hev=abs(p[1]-p[0])>thresh or abs(q[1]-q[0])>thresh
        clamp=lambda v:max(-128,min(127,v))
        f=clamp((clamp(p[1]-q[1]) if hev else 0)+3*(q[0]-p[0]))
        f1=clamp(f+4)>>3;f2=clamp(f+3)>>3
        a[center]=clamp(q[0]-128-f1)+128;a[center-step]=clamp(p[0]-128+f2)+128
        if not hev:
            f=(f1+1)>>1
            a[center+step]=clamp(q[1]-128-f)+128;a[center-2*step]=clamp(p[1]-128+f)+128

def edge_map(geometry,splits=None):
    w,h=geometry
    need(w%64==0 and (h%64==0 or geometry==(1920,1080)),"deblock geometry")
    cols,rows=w//64,(h+63)//64
    if splits is None:splits=[False]*(cols*rows)
    need(h%64==0 or not any(splits),"partial-edge split unsupported")
    need(len(splits)==cols*rows and all(type(v) is bool for v in splits),"partition map")
    # one entry per 32x32 luma cell, identity of prediction/TX block
    cells=[]
    for y in range(rows*2):
        for x in range(cols*2):
            i=(y//2)*cols+x//2
            cells.append((i,(y%2)*2+x%2 if splits[i] else -1))
    return cells

def grid_edges(geometry,splits,grid):
    """Validate a complete dyadic 16-cell luma transform cover and assign IDs."""
    w,h=geometry;cols=w//16
    need(h%64==0 and len(grid)==cols*(h//16),"TX grid geometry")
    if splits is None:splits=[False]*(w//64)*(h//64)
    result=[]
    for y in range(h//16):
        for x in range(cols):
            n=grid[y*cols+x]
            need(type(n) is int and n in (16,32,64),"TX grid size")
            need(n!=64 or not splits[(y//4)*(w//64)+x//4],"TX crosses prediction boundary")
            k=n//16;ox=x//k*k;oy=y//k*k
            need(all(grid[j*cols+i]==n for j in range(oy,oy+k) for i in range(ox,ox+k)),"TX grid cover")
            result.append((ox,oy,n))
    return result

def apply(raw,geometry,splits=None,level=0,chroma=0,sharpness=0,tx_splits=None,tx_grid=None):
    levels=config(level,chroma,sharpness);w,h=geometry
    need(type(raw) is bytes and len(raw)==w*h*3//2,"filter frame")
    cells=edge_map(geometry,splits)
    luma=cells
    if tx_splits is not None:
        if splits is None:splits=[False]*len(tx_splits)
        need(len(tx_splits)==len(splits) and all(type(v) is bool for v in tx_splits)
            and not any(a and b for a,b in zip(splits,tx_splits)),"transform map")
        luma=edge_map(geometry,[a or b for a,b in zip(splits,tx_splits)])
    if tx_grid is not None:
        need(tx_splits is None,"exclusive TX maps")
        luma=grid_edges(geometry,splits,tx_grid)
    if not level:return raw
    out=[];off=0
    for p in range(3):
        s=1 if not p else 2;n=16 if not p and tx_grid is not None else 32//s;pw,ph=w//s,h//s;cols=pw//n
        a=bytearray(raw[off:off+pw*ph]);off+=pw*ph
        lvl=levels[0 if not p else p+1]
        edges=cells if p else luma
        if lvl:
            for y in range(0,ph,n):
                for x in range(n,pw,n):
                    i=(y//n)*cols+x//n
                    if edges[i]!=edges[i-1]:
                        for j in range(min(n,ph-y)):sample_filter(a,(y+j)*pw+x,1,p!=0,lvl,sharpness)
            for y in range(n,ph,n):
                for x in range(0,pw,n):
                    i=(y//n)*cols+x//n
                    if edges[i]!=edges[i-cols]:
                        for j in range(n):sample_filter(a,y*pw+x+j,pw,p!=0,lvl,sharpness)
        out.append(bytes(a))
    return b"".join(out)
