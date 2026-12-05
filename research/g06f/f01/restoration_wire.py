"""Luma Wiener restoration syntax, 64x64 units, fixed separable kernels."""
CDF=(11570,32768)
UNIFORM=(16384,32768)
MIN=(-5,-23,-17);MAX=(10,8,46);K=(1,2,3);MID=(3,-7,15)
def need(ok,msg):
    if not ok:raise ValueError(msg)
def config(tap):
    if tap is None or (type(tap) is int and 1<=tap<=46):return tap
    need(isinstance(tap,(tuple,list)) and len(tap)==6 and
        all(type(v) is int and MIN[i%3]<=v<=MAX[i%3] for i,v in enumerate(tap)),"Wiener coefficients")
    return tuple(tap)
def taps(tap):
    tap=config(tap)
    need(tap is not None,"Wiener enabled")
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
def initial():return [list(MID),list(MID)]
def write_unit(add,refs,tap):
    # Pass order: vertical, horizontal.
    add("use_wiener",1,CDF)
    for p,values in enumerate(taps(tap)):
        for j,v in enumerate(values):
            for b in signed_bits(MIN[j],MAX[j]+1,K[j],refs[p][j],v):
                add("lr_wiener_bit",b,UNIFORM)
            refs[p][j]=v
def read_unit(e,refs,tap):
    need(e.read(CDF)==1,"Wiener unit enabled")
    for p,values in enumerate(taps(tap)):
        for j,v in enumerate(values):
            actual=read_signed(e,MIN[j],MAX[j]+1,K[j],refs[p][j])
            need(actual==v,"Wiener tap profile")
            refs[p][j]=actual
