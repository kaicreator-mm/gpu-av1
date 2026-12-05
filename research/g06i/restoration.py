"""Restricted luma Wiener: horizontal symmetric 3-tap, vertical identity.

All 64x64 restoration units use the same filter. Vertical identity makes
stripe replacement rows irrelevant; there is no cross-stripe vertical
dependency. Chroma is unmodified. No super-resolution.
"""
from restoration_wire import config
def validate(raw,geometry,tap):
    config(tap);w,h=geometry
    if tap is None or geometry not in ((192,256),(640,384),(1920,1088)) or type(raw) is not bytes or len(raw)!=w*h*3//2:
        raise ValueError("Wiener frame")
def apply(raw,geometry,tap):
    validate(raw,geometry,tap);w,h=geometry
    out=bytearray(raw)
    for y in range(h):
        for x in range(w):
            i=y*w+x
            v=tap*(raw[y*w+max(0,x-1)]+raw[y*w+min(w-1,x+1)])+(128-2*tap)*raw[i]
            # AV1 8-bit two-pass Wiener rounding, even for identity V.
            mid=max(0,min(8191,(v+16384+4)>>3))
            out[i]=max(0,min(255,(mid-2048+8)>>4))
    return bytes(out)
