"""AV1 spatial MV stack, restricted square32/64, single LAST, even integer or half-pel MV.
All cell positions in 32-luma units; scans use 4x4 luma units.
Spec 4f2ff415 section 7.10.2, no temporal/compound/warp.
"""
import mv_contract as mv

def legal(v,x,y,size,g,radius,half=False):
    w,h=g
    return (type(v) is tuple and len(v)==2 and all(type(a) is int and abs(a)<=radius*8 and a%(4 if half else 16)==0 for a in v)
        and 0<=x*256+v[1]<=8*(w-size) and 0<=y*256+v[0]<=8*(h-size))

def native_candidate(v,x,y,size,g,radius,visible_height,half=False):
    """Conservative native profile: full visible current and reference blocks."""
    return legal(v,x,y,size,g,radius,half) and (visible_height is None or (y*32+size<=visible_height and y*256+v[0]<=8*(visible_height-size)))

def stack(cell,x,y,size,g,radius):
    mv.need(size in (32,64) and radius in (16,32),"partition MV profile")
    w,h=g;mx,my=x*8,y*8;k=size//4
    weights={};new=0
    def at(col,row):
        if not (0<=col<w//4 and 0<=row<h//4):return None
        return cell(col//8,row//8)
    def add(c,weight):
        nonlocal new
        if c is None:return False
        n,_,_,vector=c[:4]
        new+=int(vector!=mv.ZERO)
        if vector in weights:weights[vector]+=weight
        elif len(weights)<8:weights[vector]=weight
        return True
    def scan(d,vertical):
        found=False;i=0
        while i<k:
            offset=int(abs(d)>1)
            c=at(mx+d,my+i+offset) if vertical else at(mx+i+offset,my+d)
            if c is None:break
            n=min(k,c[0]//4)
            found=add(c,n*2) or found;i+=n
        return found
    above=scan(-1,False);left=scan(-1,True)
    above=add(at(mx+k,my-1),4) or above
    close=int(above)+int(left);nearest=list(weights);num_new=new
    for v in nearest:weights[v]+=640
    above=add(at(mx-1,my-1),4) or above
    above=scan(-3,False) or above;left=scan(-3,True) or left
    above=scan(-5,False) or above;left=scan(-5,True) or left
    total=int(above)+int(left)
    order=sorted(nearest,key=lambda v:-weights[v])+sorted((v for v in weights if v not in nearest),key=lambda v:-weights[v])
    num=len(order)
    # Same-LAST extra scans cannot introduce a new vector; global fill doesn't
    # increment count. Restricted magnitude cannot hit extended MV clamp.
    drl=[(int(weights[order[i+1]]<640) if weights[v]>=640 else 2) if i+1<num else 0 for i,v in enumerate(order)]
    return dict(num=num,pred=order[0] if num else mv.ZERO,new_ctx=min(total,1) if not close else (3 if close==1 else 5)-int(num_new>0),
        drl=drl,weights=[weights[v] for v in order],stack=order,close=close,total=total)

def symbols(info,v,radius,half=False):
    ctx=info["new_ctx"]
    if v==mv.ZERO:return [mv.binary("new_mv",1,mv.NEW[ctx],ctx),mv.binary("zero_mv",0,2175,0)]
    rows=[mv.binary("new_mv",0,mv.NEW[ctx],ctx)]
    if info["num"]>1:rows.append(mv.binary("drl_mode",0,mv.DRL[info["drl"][0]],info["drl"][0]))
    dy,dx=(a-b for a,b in zip(v,info["pred"]))
    rows.append(mv.symbol("mv_joint",2*int(dy!=0)+int(dx!=0),mv.JOINT,0))
    for axis,d in enumerate((dy,dx)):
        if d:rows.extend(mv.component(d,axis,radius,half))
    return rows

def read(e,info,radius,half=False):
    if e.read((mv.NEW[info["new_ctx"]],32768)):
        e.expect((2175,32768),0);return mv.ZERO
    if info["num"]>1:e.expect((mv.DRL[info["drl"][0]],32768),0)
    joint=e.read(mv.JOINT);delta=[0,0]
    for axis,mask in ((0,2),(1,1)):
        if joint&mask:
            neg=e.read((16384,32768));cls=e.read(mv.CLASS)
            mv.need(cls<=(5 if radius==32 else 4),"MV class")
            if cls==0:
                d=e.read((216*128,32768));fr=e.read(mv.FR0[d]);mv.need(half or fr==3,"integer fraction");mag=d*8+fr*2+2
            else:
                d=sum(e.read((mv.BIT[j],32768))<<j for j in range(cls))
                fr=e.read(mv.FR);mv.need(half or fr==3,"integer fraction");mag=(2<<(cls+2))+8*d+fr*2+2
            delta[axis]=-mag if neg else mag
    v=tuple(a+b for a,b in zip(info["pred"],delta))
    mv.need(v!=mv.ZERO,"nonzero NEWMV")
    return v
