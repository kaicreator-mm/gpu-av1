"""Luma Wiener restoration syntax, 64x64 units, fixed separable kernels."""
CDF=(11570,32768)
UNIFORM=(16384,32768)
MIN=(-5,-23,-17);MAX=(10,8,46);K=(1,2,3);MID=(3,-7,15)
def need(ok,msg):
    if not ok:raise ValueError(msg)
SGR_CDF=(16855,32768)
SGR_SCALE=(2589,1618,1177,925)
SGR_R2_SCALE=(140,112,93,80,70,58,47,37,30,25,0,0,0,0,56,22)
SGR_R1_SCALE=(3236,2158,1618,1438,1295,1177,1079,996,925,863,*SGR_SCALE,0,0)
def is_sgr(tap):return isinstance(tap,(tuple,list)) and len(tap) in (3,4) and tap[0]=="sgr"
def sgr_values(tap):
    t=config(tap)
    return (t[1],0,t[2]) if len(t)==3 else tuple(t[1:])
def config(tap):
    if is_sgr(tap):
        if len(tap)==3:
            _,ep,xqd=tap
            need(type(ep) is int and 10<=ep<=13 and type(xqd) is int and -32<=xqd<=95,"SGR radius-one parameters")
        else:
            _,ep,x0,x1=tap
            need(all(type(v) is int for v in (ep,x0,x1)) and 0<=ep<=15 and -96<=x0<=31 and -32<=x1<=95,"SGR full parameters")
            need(not 10<=ep<=13 or x0==0,"inactive radius-two coefficient")
            need(ep<14 or x1==95,"inactive radius-one coefficient")
        return tuple(tap)
    if tap in ("auto","switchable"):return tap
    if isinstance(tap,(tuple,list)) and len(tap)==18:
        planes=tuple(config(tap[i:i+6]) for i in (0,6,12))
        need(all(p[0]==p[3]==0 for p in planes[1:]),"chroma outer taps must be zero")
        return tuple(v for p in planes for v in p)
    if tap is None or (type(tap) is int and 1<=tap<=46):return tap
    need(isinstance(tap,(tuple,list)) and len(tap)==6 and
        all(type(v) is int and MIN[i%3]<=v<=MAX[i%3] for i,v in enumerate(tap)),"Wiener coefficients")
    return tuple(tap)
def taps(tap):
    tap=config(tap)
    need(tap is not None and tap!="auto","Wiener enabled")
    return ((0,0,0),(0,0,tap)) if type(tap) is int else (tap[:3],tap[3:])
def kernel(v):
    a,b,c=v
    return (a,b,c,128-2*(a+b+c),c,b,a)
def inverse_recenter(r,v):
    if v>2*r:return v
    return r-(v+1)//2 if v&1 else r+v//2
def decode_value(mx,r,v):
    return inverse_recenter(r,v) if 2*r<=mx else mx-1-inverse_recenter(mx-1-r,v)
def literal(v,n):
    return [(v>>i)&1 for i in range(n-1,-1,-1)]
def ns_bits(n,v):
    need(0<=v<n,"NS domain")
    w=n.bit_length();m=(1<<w)-n
    return literal(v,w-1) if v<m else literal(v+m,w)
def read_ns(e,n):
    w=n.bit_length();m=(1<<w)-n
    v=read_literal(e,w-1)
    return v if v<m else (v<<1)-m+e.bit()
def read_literal(e,n):
    v=0
    for _ in range(n):v=2*v+e.bit()
    return v
def subexp_bits(n,k,v):
    need(0<=v<n,"subexp domain")
    i=mk=0;bits=[]
    while True:
        b=k+i-1 if i else k;a=1<<b
        if n<=mk+3*a:return bits+ns_bits(n-mk,v-mk)
        if v<mk+a:return bits+[0]+literal(v-mk,b)
        bits.append(1);mk+=a;i+=1
def read_subexp(e,n,k):
    i=mk=0
    while True:
        b=k+i-1 if i else k;a=1<<b
        if n<=mk+3*a:return mk+read_ns(e,n-mk)
        if not e.bit():return mk+read_literal(e,b)
        mk+=a;i+=1
def signed_bits(low,high,k,r,v):
    n=high-low
    z=next(i for i in range(n) if decode_value(n,r-low,i)==v-low)
    return subexp_bits(n,k,z)
def read_signed(e,low,high,k,r):
    n=high-low
    return low+decode_value(n,r-low,read_subexp(e,n,k))
def is_yuv(tap):return isinstance(tap,(tuple,list)) and len(tap)==18
def initial():return [list(MID),list(MID)]
def frame_refs(tap):
    if tap=="switchable":return [initial(),[-32,31]]
    if is_sgr(tap):return [-32,31]
    return [initial() for _ in range(3)] if is_yuv(tap) else initial()
def symbol_budget(tap):return (192 if is_yuv(tap) else 64) if tap is not None else 0
def write_sgr(add,refs,tap,flag=True):
    ep,x0,x1=sgr_values(tap)
    if flag:add("use_sgrproj",1,SGR_CDF)
    for b in literal(ep,4):add("lr_sgr_set_bit",b,UNIFORM)
    for i,(scale,v,lo,hi) in enumerate(((SGR_R2_SCALE[ep],x0,-96,32),(SGR_R1_SCALE[ep],x1,-32,96))):
        if scale:
            for b in signed_bits(lo,hi,4,refs[i],v):add("lr_sgr_xqd_bit",b,UNIFORM)
        refs[i]=v
def read_sgr(e,refs,tap,flag=True):
    if flag:need(e.read(SGR_CDF)==1,"SGR unit enabled")
    ep=read_literal(e,4)
    x0=read_signed(e,-96,32,4,refs[0]) if SGR_R2_SCALE[ep] else 0
    x1=read_signed(e,-32,96,4,refs[1]) if SGR_R1_SCALE[ep] else min(95,128-x0)
    choice=("sgr",ep,x0,x1)
    if tap!="switchable":need((ep,x0,x1)==sgr_values(tap),"SGR profile")
    refs[:]=[x0,x1]
    return choice
def write_frame_unit(add,refs,tap):
    if is_sgr(tap):return write_sgr(add,refs,tap)
    if not is_yuv(tap):return write_unit(add,refs,tap)
    for p in range(3):write_unit(add,refs[p],tap[p*6:p*6+6],p!=0)
def read_frame_unit(e,refs,tap):
    if tap=="switchable":return read_switchable(e,refs)
    if is_sgr(tap):return read_sgr(e,refs,tap)
    if not is_yuv(tap):return read_unit(e,refs,tap)
    for p in range(3):read_unit(e,refs[p],tap[p*6:p*6+6],p!=0)
def write_unit(add,refs,tap,chroma=False,flag=True):
    # Pass order: vertical, horizontal.
    if flag:add("use_wiener",int(tap is not None),CDF)
    if tap is None:return
    for p,values in enumerate(taps(tap)):
        for j,v in enumerate(values):
            if chroma and j==0:
                need(v==0,"chroma outer tap");continue
            for b in signed_bits(MIN[j],MAX[j]+1,K[j],refs[p][j],v):
                add("lr_wiener_bit",b,UNIFORM)
            refs[p][j]=v
def read_unit(e,refs,tap,chroma=False,flag=True):
    if tap in ("auto","switchable"):
        if flag and not e.read(CDF):return None
        values=[]
        for p in range(2):
            for j in range(3):
                actual=read_signed(e,MIN[j],MAX[j]+1,K[j],refs[p][j])
                refs[p][j]=actual;values.append(actual)
        choice=tuple(values)
        need(choice in PORTFOLIO,"Wiener auto palette")
        return choice
    need(e.read(CDF)==1,"Wiener unit enabled")
    for p,values in enumerate(taps(tap)):
        for j,v in enumerate(values):
            if chroma and j==0:
                need(v==0,"chroma outer tap");continue
            actual=read_signed(e,MIN[j],MAX[j]+1,K[j],refs[p][j])
            need(actual==v,"Wiener tap profile")
            refs[p][j]=actual

# The auto encoder uses these full six-coefficient profiles; decoder
# consumes actual unit syntax and checks the admitted profile.
PORTFOLIO=(None,(0,0,0,0,0,8),(0,0,8,0,0,8),(2,-6,12,3,-7,15))

SWITCH_CDF=(9413,22581,32768)
SWITCH_PORTFOLIO=PORTFOLIO+(("sgr",10,0,32),("sgr",0,-24,32),("sgr",14,-32,95))
def palette(mode):
    need(mode in ("auto","switchable"),"restoration selection profile")
    return SWITCH_PORTFOLIO if mode=="switchable" else PORTFOLIO
def write_switchable(add,refs,choice):
    need(choice in SWITCH_PORTFOLIO,"switchable portfolio")
    typ=0 if choice is None else 2 if is_sgr(choice) else 1
    add("restoration_type",typ,SWITCH_CDF)
    if typ==1:write_unit(add,refs[0],choice,flag=False)
    elif typ==2:write_sgr(add,refs[1],choice,flag=False)
def read_switchable(e,refs):
    typ=e.read(SWITCH_CDF)
    if typ==0:return None
    choice=read_unit(e,refs[0],"switchable",flag=False) if typ==1 else read_sgr(e,refs[1],"switchable",flag=False)
    need(choice in SWITCH_PORTFOLIO,"switchable palette")
    return choice
def write_selected(add,refs,choice,mode):
    if mode=="switchable":write_switchable(add,refs,choice)
    else:write_unit(add,refs,choice)
