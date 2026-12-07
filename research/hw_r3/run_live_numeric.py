"""Actual full resized encode plus native1080p first-two-SB differential."""
import argparse,sys,json,hashlib
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT/"g06i"))
from encode_cli import NativeCPU,execute
from codec_aligned import edge_pad
import adaptive_partition as ap
from live_numeric import Live,instrument
sha=lambda b:hashlib.sha256(b).hexdigest()
def main():
    p=argparse.ArgumentParser()
    for k in ("input","native-input","native-reference","native","motion","out"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--reference-sha256",required=True);a=p.parse_args()
    raw=a.input.read_bytes();assert sha(raw)=="b422499a5225796bcc20cc092c9c6fd1b9b71e52c5c79cbe62dcd068d5488b96"
    assert sha(a.native.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe" and sha(a.motion.read_bytes())=="2534360932f30a6975b1edae6aeab59941e96c9b4fc6f80951bf2f4beebc5248"
    assert not a.out.exists()
    g=(640,384);make=lambda geom:NativeCPU(a.native,geom,qindex=208,max_frames=4)
    def encode():return execute(raw,(0,),make(g),a.motion,adaptive=True,adaptive_inter=True,rd_zero=True,partition_motion=True,half=True,intra_tx=True,tx_select=2)
    original=ap.encode_frame;reports=[]
    def observed(raw,index,native,geometry,reference=None,*args,**kw):
        if reference is None:return original(raw,index,native,geometry,reference,*args,**kw)
        live=Live(native,raw,reference,index,geometry,None,ap.prepare_candidates)
        with instrument(live):r=original(raw,index,native,geometry,reference,*args,**kw)
        reports.append(live.close());return r
    v,y,l,_=encode()
    with patch.object(ap,"encode_frame",observed):v2,y2,l2,_=encode()
    assert (v,y,l)==(v2,y2,l2) and len(reports)==1
    native=a.native_input.read_bytes();assert sha(native)=="0aed5919cdebf1fa70d13c9e126600ad67ef183c8e35a1d34f8050597a820daa"
    ref=a.native_reference.read_bytes();assert sha(ref)==a.reference_sha256 and len(ref)==1920*1080*3//2
    geom=(1920,1088);f=1920*1080*3//2;srcraw=edge_pad(native[f:2*f],(1920,1080));ref=edge_pad(ref,(1920,1080))
    w,h=geom;src=(srcraw[:w*h],srcraw[w*h:w*h*5//4],srcraw[w*h*5//4:])
    def native_prefix(live_on):
        n=make(geom);n.tx_numeric_reuse=dict(portfolios=0,requests=0,hits=0,misses=0,ac_avoided=0,ac_computed=0,peak_entries=0)
        n.tx_prune_stats=dict(portfolios=0,full_shapes=0,evaluated_shapes=0,root64=0,refined64=0)
        n.motion_search_stats=dict(leaves=0,full_vectors=0,distinct_vectors=0,evaluated_vectors=0,nonzero_evaluated=0)
        out=[bytearray(len(p)) for p in src];cells={};rows=[]
        def run():
            for bx in (0,1):
                t,costs=ap.choose_sb(src,out,cells,geom,bx,0,1,n,ref,True,srcraw,16,True,2,False,1080)
                t.commit();rows.append(dict(costs=costs,leaves=t.leaves,rows=t.rows))
            return rows,cells,tuple(map(bytes,out))
        if not live_on:return run(),None
        live=Live(n,srcraw,ref,1,geom,1080,ap.prepare_candidates)
        with instrument(live):r=run()
        return r,live.close()
    a0,_=native_prefix(False);a1,nr=native_prefix(True);assert a0==a1
    res=dict(schema="hw-r3.b02.live-fixed.v1",exact=True,resized=dict(frames=2,input_sha256=sha(raw),ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),live=reports[0]),native=dict(geometry=[1920,1080],scope="actual first two P-frame superblocks from pinned source and decoded reference, not a full native encode",input_sha256=sha(native),reference_sha256=a.reference_sha256,decision_rows_sha256=sha(json.dumps(a0[0],sort_keys=True,separators=(",",":")).encode()),partial_recon_sha256=sha(b"".join(a0[2])),live=nr),scope="serial diagnostic live admission of fixed GLOBALMV root and mandatory TX32 children without prior capture, original contextual consumption; no physical parallelism or acceleration claim")
    a.out.write_text(json.dumps(res,indent=2,sort_keys=True)+"\n");print(json.dumps(res,sort_keys=True),flush=True)
if __name__=="__main__":main()
