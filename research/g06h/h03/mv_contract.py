"""H03 preparation-only restricted normative MV symbol model; no bitstream writer.
Pinned AV1 spec 4f2ff41559ab4ac241d1957a17e1f1c2814e26d2.
All previous raster blocks: full SB64, single LAST, GLOBALMV(identity) or NEWMV.
Coordinates (dy,dx) in eighth-luma-sample units, not search result pixel order.
"""
NEW=(24035,16630,15339,8386,12222,4676)
DRL=(13104,24560,18945)
JOINT=(4096,11264,19328,32768)
CLASS=(28672,30976,31858,32320,32551,32656,32740,32757,32762,32767,32768)
FR0=((16384,24576,26624,32768),(12288,21248,24128,32768))
FR=(8192,17408,21248,32768)
BIT=tuple(v*128 for v in (136,140,148,160,176,192,224,234,234,240))
ZERO=(0,0)
def need(ok,msg):
    if not ok:raise ValueError(msg)
def legal(mv,x,y,w,h,radius=16,half=False):
    return (type(mv) is tuple and len(mv)==2 and
        all(type(v) is int and -8*radius<=v<=8*radius and v%(4 if half else 16)==0 for v in mv) and
        0<=512*x+mv[1]<=8*(w-64) and 0<=512*y+mv[0]<=8*(h-64))

def stack(committed,x,y,geometry=(192,256),ordered_local=False,radius=16,half=False):
    """Exact specialization of find_mv_stack, sections 7.10.2.2–14.
    Explicit complete raster prefix required, no missing or speculative state.
    """
    need(geometry in ((192,256),(640,384),(1920,1088)),"geometry")
    need(radius in (16,32),"motion radius")
    w,h=geometry;cols,rows=w//64,h//64
    need(type(x) is int and type(y) is int and 0<=x<cols and 0<=y<rows,"block")
    def valid_neighbor(cx,cy,mode,mv):
        need(mode in ("GLOBALMV","NEWMV") and legal(mv,cx,cy,w,h,radius,half) and
            ((mode=="GLOBALMV" and mv==ZERO) or (mode=="NEWMV" and mv!=ZERO)),"neighbor domain")
    if ordered_local:
        need(len(committed)==y*cols+x and (x,y) not in committed,"ordered local prefix")
    else:
        expected={(i%cols,i//cols) for i in range(y*cols+x)}
        need(set(committed)==expected,"complete ordered raster prefix")
        for (cx,cy),(mode,mv) in committed.items():valid_neighbor(cx,cy,mode,mv)
    weights={};nearest=[];scans=[];new_count=0
    def add(name,cx,cy,weight,close):
        nonlocal new_count
        if (cx,cy) not in committed:return
        mode,mv=committed[cx,cy]
        valid_neighbor(cx,cy,mode,mv)
        if close:
            new_count+=int(mode=="NEWMV")
        if mv not in weights:
            weights[mv]=0
            if close:nearest.append(mv)
        weights[mv]+=weight
        scans.append(dict(scan=name,xy=(cx,cy),mv=mv,weight=weight,close=close))
    # Each row/col scan visits one full-size neighbor: len=16, weight=32.
    add("above",x,y-1,32,True)
    add("left",x-1,y,32,True)
    add("top_right",x+1,y-1,4,True)
    close_matches=int(y>0)+int(x>0)
    for mv in nearest:weights[mv]+=640
    add("top_left",x-1,y-1,4,False)
    # MiRow/MiCol multiples of 16; offsets -3,-5 and orthogonal +1
    # still lie in those same above/left full SB64 neighbors.
    add("row_-3",x,y-1,32,False)
    add("col_-3",x-1,y,32,False)
    add("row_-5",x,y-1,32,False)
    add("col_-5",x-1,y,32,False)
    # All neighbors match LAST. Extra-search above/left can only duplicate
    # candidates already present. Global fill does NOT increment NumMvFound.
    extra=[mv for mv in weights if mv not in nearest]
    ordered=sorted(nearest,key=lambda mv:-weights[mv])+sorted(extra,key=lambda mv:-weights[mv])
    need(len(ordered)<=4,"bounded distinct spatial candidates")
    num=len(ordered);drl=[]
    for i,mv in enumerate(ordered):
        z=0
        if i+1<num:
            if weights[mv]>=640:z=int(weights[ordered[i+1]]<640)
            else:z=2
        drl.append(z)
    # Stack clamp margin = MV_BORDER + 64*8 = 640; legal stored
    # vectors magnitude <=128 cannot hit the extended-frame bounds.
    pred=ordered[0] if num else ZERO
    return dict(**({"radius":radius} if radius!=16 else {}),**({"half":True} if half else {}),geometry=geometry,xy=(x,y),num=num,nearest=len(nearest),stack=ordered+([ZERO]*(2-num) if num<2 else []),
        weights=[weights[mv] for mv in ordered],new_count=new_count,close_matches=close_matches,
        total_matches=close_matches,new_ctx=(0 if not close_matches else (3 if close_matches==1 else 5)-int(new_count>0)),
        zero_ctx=0,drl=drl,pred=pred,scans=scans)
def symbol(field,val,cdf,context):
    need(0<=val<len(cdf) and cdf[-1]==32768,"symbol")
    return dict(field=field,value=val,cdf=cdf,context=context)
def binary(field,val,c,ctx):
    return symbol(field,val,(c,32768),ctx)
def component(delta,axis,radius=16,half=False):
    need(type(delta) is int and delta and abs(delta)<=16*radius and delta%(4 if half else 16)==0 and axis in (0,1),"component")
    m=abs(delta);fr=((m-1)>>1)&3;cls=max(0,(m-1).bit_length()-4)
    rows=[binary("mv_sign",int(delta<0),16384,(0,axis)),symbol("mv_class",cls,CLASS,(0,axis))]
    if cls==0:
        d=(m-1)>>3
        rows+=[binary("mv_class0_bit",d,216*128,(0,axis)),
               symbol("mv_class0_fr",fr,FR0[d],(0,axis,d))]
    else:
        d=(m-(2<<(cls+2))-1)>>3
        need(0<=d<1<<cls,"class offset")
        rows.extend(binary("mv_bit",(d>>i)&1,BIT[i],(0,axis,i)) for i in range(cls))
        rows.append(symbol("mv_fr",fr,FR,(0,axis)))
    return rows
def mode_symbols(info,mv):
    """Symbols after fixed is_inter/single_ref; RefMvIdx=0 only.
    GLOBALMV identity is zero. Nonzero NEWMV may have zero differential.
    """
    need(legal(mv,*info["xy"],*info["geometry"],info.get("radius",16),info.get("half",False)),"selected MV")
    ctx=info["new_ctx"]
    if mv==ZERO:return [binary("new_mv",1,NEW[ctx],ctx),binary("zero_mv",0,2175,0)]
    rows=[binary("new_mv",0,NEW[ctx],ctx)]
    if info["num"]>1:rows.append(binary("drl_mode",0,DRL[info["drl"][0]],info["drl"][0]))
    dy,dx=(a-b for a,b in zip(mv,info["pred"]))
    rows.append(symbol("mv_joint",2*int(dy!=0)+int(dx!=0),JOINT,0))
    if dy:rows.extend(component(dy,0,info.get("radius",16),info.get("half",False)))
    if dx:rows.extend(component(dx,1,info.get("radius",16),info.get("half",False)))
    return rows
