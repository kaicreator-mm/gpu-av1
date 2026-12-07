"""Unscaled 8-bit EIGHTTAP prediction and local half-pel refinement.

MV coordinates are eighth-luma units, plane offsets are sixteenth samples.
Only full nominal SB geometry and the existing 1080 padded edge are supported.
"""
TAPS=(
 (0,0,0,128,0,0,0,0),(0,2,-6,126,8,-2,0,0),
 (0,2,-10,122,18,-4,0,0),(0,2,-12,116,28,-8,2,0),
 (0,2,-14,110,38,-10,2,0),(0,2,-14,102,48,-12,2,0),
 (0,2,-16,94,58,-12,2,0),(0,2,-14,84,66,-12,2,0),
 (0,2,-14,76,76,-14,2,0),(0,2,-12,66,84,-14,2,0),
 (0,2,-12,58,94,-16,2,0),(0,2,-12,48,102,-14,2,0),
 (0,2,-10,38,110,-14,2,0),(0,2,-8,28,116,-12,2,0),
 (0,0,-4,18,122,-10,2,0),(0,0,-2,8,126,-6,2,0))
def plane_params(geometry,p,bx,by,vector,visible_height=None):
    w,h=geometry;scale=1 if p==0 else 2;n=64//scale
    off=(0,w*h,w*h*5//4)[p];pw=w//scale;ph=(visible_height or h)//scale
    return off,pw,ph,bx*n,by*n,n,vector[1]*2//scale,vector[0]*2//scale

def scalar(ref,geometry,p,bx,by,vector,visible_height=None):
    return scalar_params(ref,*plane_params(geometry,p,bx,by,vector,visible_height))

def scalar_params(ref,off,w,h,x,y,n,dx,dy):
    ix,fx=divmod(dx,16);iy,fy=divmod(dy,16)
    clip=lambda v,m:max(0,min(m-1,v))
    tmp=[]
    for j in range(n+7):
        row=off+clip(y+iy+j-3,h)*w
        tmp.append([(sum(c*ref[row+clip(x+ix+i+k-3,w)] for k,c in enumerate(TAPS[fx]) if c)+4)//8 for i in range(n)])
    return [max(0,min(255,(sum(c*tmp[j+k][i] for k,c in enumerate(TAPS[fy]) if c)+1024)//2048))
        for j in range(n) for i in range(n)]

def refine(native,raw,ref,geometry,bx,by,seed,radius,visible_height=None):
    import mv_contract as mv
    w,h=geometry;source=[]
    for p in range(3):
        off,pw,_,x,y,n,_,_=plane_params(geometry,p,bx,by,mv.ZERO,visible_height)
        source.append(b"".join(raw[off+(y+j)*pw+x:off+(y+j)*pw+x+n] for j in range(n)))
    scores={}
    def score(v):
        if v not in scores:
            s=0
            for p,n in enumerate((64,32,32)):
                pred=native.predict_subpel(ref,geometry,p,bx,by,v,visible_height)
                s+=native.byte_sse(n,source[p],pred)
            scores[v]=(s,abs(v[0])+abs(v[1]),v[0],v[1])
        return scores[v]
    best=seed
    # Refine both coarse nonzero and zero basins, then return one best
    # nonzero candidate; GLOBALMV remains an explicit separate RD option.
    for center in (seed,mv.ZERO):
        current=center
        for step in (8,4):
            candidates=[(current[0]+dy,current[1]+dx) for dy in (-step,0,step) for dx in (-step,0,step)]
            valid=[v for v in candidates if v!=mv.ZERO and mv.legal(v,bx,by,w,h,radius,half=True)]
            if valid:current=min(valid,key=score)
            if current!=mv.ZERO and score(current)<score(best):best=current
    return best

def partition_params(g,p,x,y,size,v,visible_height=None):
    w,h=g;s=1 if p==0 else 2
    return (0,w*h,w*h*5//4)[p],w//s,(visible_height or h)//s,x*32//s,y*32//s,size//s,v[1]*2//s,v[0]*2//s

def partition_scalar(ref,g,p,x,y,size,v,visible_height=None):
    return scalar_params(ref,*partition_params(g,p,x,y,size,v,visible_height))

def refine_partition(native,raw,ref,g,x,y,size,seed,radius,visible_height=None,predictions=None,candidate_scores=None):
    gpu=getattr(native,"partition_motion_gpu",None)
    if gpu is not None and gpu.fractional:
        return native.refine_partition_gpu(raw,ref,g,x,y,size,seed,radius,visible_height,predictions,candidate_scores)
    from partition_mv import native_candidate
    from mv_contract import ZERO
    source=[]
    for p in range(3):
        off,w,h,px,py,n,_,_=partition_params(g,p,x,y,size,ZERO)
        source.append(b"".join(raw[off+(py+j)*w+px:off+(py+j)*w+px+n] for j in range(n)))
    if not native_candidate(seed,x,y,size,g,radius,visible_height,True):seed=ZERO
    scores={};retained={};lowest=None
    # Retain at most the seed and lowest-scored candidate, as immutable bytes.
    # If the final search choice was not retained, the caller computes it normally.
    # Scores and search ordering are unchanged; no cross-leaf state.
    def score(v):
        nonlocal lowest
        if v not in scores:
            planes=tuple(native.predict_partition(ref,g,p,x,y,size,v) if visible_height is None else native.predict_partition(ref,g,p,x,y,size,v,visible_height) for p in range(3))
            s=sum(native.byte_sse(size if p==0 else size//2,source[p],planes[p]) for p in range(3))
            scores[v]=(s,abs(v[0])+abs(v[1]),v[0],v[1])
            if predictions is not None:
                if lowest is None or scores[v]<scores[lowest]:
                    if lowest is not None and lowest!=seed:retained.pop(lowest,None)
                    lowest=v
                if v==seed or v==lowest:retained[v]=tuple(bytes(p) for p in planes)
        return scores[v]
    best=seed
    for center in (seed,ZERO):
        current=center
        for step in (8,4):
            valid=[(current[0]+dy,current[1]+dx) for dy in (-step,0,step) for dx in (-step,0,step)
                if (current[0]+dy,current[1]+dx)!=ZERO and native_candidate((current[0]+dy,current[1]+dx),x,y,size,g,radius,visible_height,True)]
            if valid:current=min(valid,key=score)
            if current!=ZERO and score(current)<score(best):best=current
    if candidate_scores is not None:
        for v in (seed,best):
            if v!=ZERO:candidate_scores[v]=score(v)[0]
    if predictions is not None:
        for v in (seed,best):
            if v in retained and any(a%16 for a in v):predictions[v]=retained[v]
    return best
