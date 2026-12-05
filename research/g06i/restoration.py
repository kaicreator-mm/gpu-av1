"""Luma Wiener restoration, fixed kernels per frame, immutable stripe inputs."""
from restoration_wire import config,taps,kernel
def validate(raw,geometry,tap):
    config(tap);w,h=geometry
    if tap is None or geometry not in ((192,256),(640,384),(1920,1088)) or type(raw) is not bytes or len(raw)!=w*h*3//2:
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
        v,hk=map(kernel,taps(tap))
        out=bytearray(raw)
        # Build horizontal intermediate rows independently for each stripe,
        # including its three virtual boundary rows.
        start=0
        while start<h:
            end=min(h,56 if start==0 else start+64)
            temp=[]
            for yy in range(start-3,end+3):
                pre,row=stripe_context(yy,start,end,h)
                a=pre_cdef if pre else raw
                base=row*w
                temp.append([max(0,min(8191,(sum(k*a[base+max(0,min(w-1,x+j-3))]
                    for j,k in enumerate(hk))+16388)>>3)) for x in range(w)])
            for y in range(start,end):
                for x in range(w):
                    total=sum(k*temp[y-start+j][x] for j,k in enumerate(v))
                    out[y*w+x]=max(0,min(255,(total-262144+1024)>>11))
            start=end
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
