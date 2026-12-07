"""Actual reference codec context and packet ownership differential."""
import argparse,ctypes as C,sys,json,struct,hashlib
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"g06i"))
from encode_cli import NativeCPU,execute
import adaptive_partition as ap
sha=lambda b:hashlib.sha256(b).hexdigest()
class CC(C.Structure):_fields_=[("cul_level",C.c_uint8),("dc_category",C.c_uint8)]
class TX(C.Structure):_fields_=[("size",C.c_uint8),("coeff",CC)]
class Cell(C.Structure):_fields_=[("present",C.c_uint8),("partition_size",C.c_uint8),("skip",C.c_uint8),("mv_y",C.c_int16),("mv_x",C.c_int16),("plane",CC*3),("luma",TX*4)]
class Packet(C.Structure):_fields_=[("data",C.POINTER(C.c_uint8)),("size",C.c_size_t),("pts",C.c_int64),("dts",C.c_int64),("duration",C.c_uint32),("key",C.c_uint32)]
def canonical(c):
    if c is None:return (0,)
    n,s,ctx,mv=c[:4];luma=c[5] if len(c)>5 else [(c[4] if len(c)>4 else n,ctx[0])]*4
    return (1,n,s,tuple(mv),tuple(map(tuple,ctx)),tuple((k,tuple(v)) for k,v in luma))
def native(c):
    if not c.present:return (0,)
    return (1,c.partition_size,c.skip,(c.mv_y,c.mv_x),tuple((v.cul_level,v.dc_category) for v in c.plane),tuple((v.size,(v.coeff.cul_level,v.coeff.dc_category)) for v in c.luma))
def make(c):
    _,n,s,mv,ctx,tx=canonical(c)
    v=Cell();v.present=1;v.partition_size=n;v.skip=s;v.mv_y,v.mv_x=mv
    for i,x in enumerate(ctx):v.plane[i]=CC(*x)
    for i,(k,x) in enumerate(tx):v.luma[i]=TX(k,CC(*x))
    return v
def main():
    p=argparse.ArgumentParser()
    for name in ("lib","input","native","motion","ivf","out"):p.add_argument("--"+name,type=Path,required=True)
    a=p.parse_args();assert not a.out.exists();lib=C.CDLL(str(a.lib.resolve()));ptr=C.c_void_p
    lib.gav1_context_create.argtypes=[C.c_uint32,C.c_uint32,C.POINTER(ptr)]
    lib.gav1_context_get.argtypes=[ptr,C.c_int32,C.c_int32,C.POINTER(Cell)]
    lib.gav1_context_commit_sb.argtypes=[ptr,C.c_uint32,C.POINTER(Cell)]
    lib.gav1_context_committed.argtypes=[ptr];lib.gav1_context_committed.restype=C.c_uint32
    lib.gav1_context_destroy.argtypes=[ptr];lib.gav1_context_destroy.restype=None
    lib.gav1_packet_create.argtypes=[ptr,C.c_size_t,C.c_int64,C.c_int64,C.c_uint32,C.c_uint32,C.POINTER(ptr)]
    lib.gav1_packet_get_view.argtypes=[ptr,C.POINTER(Packet)]
    lib.gav1_packet_destroy.argtypes=[ptr];lib.gav1_packet_destroy.restype=None
    raw=a.input.read_bytes();assert sha(raw)=="b422499a5225796bcc20cc092c9c6fd1b9b71e52c5c79cbe62dcd068d5488b96"
    assert sha(a.native.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe" and sha(a.motion.read_bytes())=="2534360932f30a6975b1edae6aeab59941e96c9b4fc6f80951bf2f4beebc5248"
    g=(640,384);grids={};checks=0;commits=0;by_frame={};old=ap.Trial.commit
    def get(h,x,y):
        nonlocal checks
        c=Cell();assert lib.gav1_context_get(h,x,y,C.byref(c))==0;checks+=1;return native(c)
    def commit(t):
        nonlocal commits
        if t.index not in grids:
            h=ptr();assert lib.gav1_context_create(*g,C.byref(h))==0;grids[t.index]=h
        h=grids[t.index];sb=t.by*10+t.bx;x=t.bx*2;y=t.by*2
        assert lib.gav1_context_committed(h)==sb
        # Real previously committed top/left and current uncommitted cells.
        for px,py in ((x-1,y),(x-1,y+1),(x,y-1),(x+1,y-1),(x,y),(x+1,y+1)):
            assert get(h,px,py)==canonical(t.cells.get((px,py)))
        arr=(Cell*4)(*(make(t.local[x+i%2,y+i//2]) for i in range(4)))
        assert lib.gav1_context_commit_sb(h,sb,arr)==0
        old(t);commits+=1
        for i in range(4):
            px,py=x+i%2,y+i//2;assert get(h,px,py)==canonical(t.cells[px,py])
        if sb==59:
            for (px,py),v in t.cells.items():assert get(h,px,py)==canonical(v)
            by_frame[str(t.index)]=len(t.cells)
    try:
        n=NativeCPU(a.native,g,qindex=208,max_frames=4)
        with patch.object(ap.Trial,"commit",commit):
            v,y,l,_=execute(raw,(0,),n,a.motion,adaptive=True,adaptive_inter=True,rd_zero=True,partition_motion=True,half=True,intra_tx=True,tx_select=2)
        assert commits==120 and by_frame=={"0":240,"1":240}
        ref=json.loads((ROOT/"hw_r3/results/b02/trace.json").read_text())
        assert sha(v)==ref["ivf_sha256"] and sha(y)==ref["recon_sha256"]
        ledger=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode());assert ledger==ref["ledger_sha256"]
    finally:
        for h in grids.values():lib.gav1_context_destroy(h)
    ivf=a.ivf.read_bytes();assert sha(ivf)=="7593e004c98a0d9f48b25f69ee3e5dd7b232363248385fc0181fbe89f57a6876" and ivf[:4]==b"DKIF"
    pos=32;packets=[];rebuilt=bytearray(ivf[:32])
    while pos<len(ivf):
        size,pts=struct.unpack_from("<IQ",ivf,pos);payload=ivf[pos+12:pos+12+size];assert len(payload)==size
        buf=C.create_string_buffer(payload);h=ptr()
        assert lib.gav1_packet_create(buf,size,pts,pts,1,int(not packets),C.byref(h))==0
        try:
            C.memset(buf,0,size);view=Packet();assert lib.gav1_packet_get_view(h,C.byref(view))==0
            got=C.string_at(view.data,view.size);assert got==payload and (view.pts,view.dts,view.duration,view.key)==(pts,pts,1,int(not packets))
            rebuilt.extend(struct.pack("<IQ",view.size,view.pts));rebuilt.extend(got);packets.append(dict(pts=pts,size=size,sha256=sha(got)))
        finally:lib.gav1_packet_destroy(h)
        pos+=12+size
    assert len(packets)==4 and rebuilt==ivf
    result=dict(schema="hw-r3.p01.context-packet.v1",exact=True,context_commits=commits,context_checks=checks,frame_cells=by_frame,ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=ledger,packet_ivf_sha256=sha(ivf),packets=packets,library_sha256=sha(a.lib.read_bytes()),scope="actual reference codec committed context differential and archived real packet ownership; not a native encoder or runtime execution")
    a.out.write_text(json.dumps(result,indent=2,sort_keys=True)+"\n");print(json.dumps(result,sort_keys=True),flush=True)
if __name__=="__main__":main()
