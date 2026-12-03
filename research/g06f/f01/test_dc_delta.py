#!/usr/bin/env python3
"""Targeted admitted DC-bound developer tests, plus new disjoint synthetic inputs."""
import argparse, hashlib, json, math, pathlib, subprocess
from unittest.mock import patch
import ac_wire as ac
import dc_wire as dc

def sha(b): return hashlib.sha256(b).hexdigest()
def reject(fn):
    try: fn()
    except RuntimeError: return
    raise AssertionError("expected domain rejection")

def synthetic(name):
    out=bytearray()
    for t in range(2):
        for plane in range(3):
            w,h=(192,256) if plane==0 else (96,128)
            for y in range(h):
                for x in range(w):
                    if name=="dark-stripes":
                        value=19+int(12*math.sin((x+3*t+plane*5)/13))+((x*97+y*73+t*41)%11)
                    elif name=="bright-fields":
                        value=244 if ((x//97+y//83+plane)%2==0) else 219
                    elif name=="colored-ramp":
                        value=18+int(220*(x+3*t)/(w+6)) if plane==0 else 208-int(180*y/h)
                    elif name=="detail":
                        value=64+((x*37+y*79+x*y*3+t*29+plane*13)%128)
                    else: raise ValueError(name)
                    out.append(max(0,min(255,value)))
    return bytes(out)

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--bin-dir",required=True,type=pathlib.Path)
    p.add_argument("--out-dir",required=True,type=pathlib.Path)
    a=p.parse_args();d=a.out_dir.resolve();d.mkdir(parents=True,exist_ok=True);b=a.bin_dir.resolve()
    controls=[]
    for size,plane in ((64,0),(32,1)):
        for sign in (-1,1):
            # Extreme DC and AC at both bounds, independent of search.
            coeff=[0]*1024;coeff[0]=sign*1023
            for i,pos in enumerate(ac.SCAN[1:]):coeff[pos]=sign*63*(-1 if i%2 else 1)
            r=ac.try_inverse(size,coeff,[128]*(size*size),0)
            if r is not None:
                assert r["dequant"][0]==(-32768 if sign<0 else 32767)
                above=[[0]*3 for _ in range(3)];left=[0]*3;ad=[[0]*3 for _ in range(3)];ld=[0]*3;rows=[]
                txb=ac.encode_txb(coeff,plane,0,0,0,above,left,ad,ld,rows)
                assert txb["eob"]==16 and txb["cul_level"]==63 and txb["dc_category"]==(1 if sign<0 else 2)
                assert sum(row["field"].startswith("golomb_") and row["position"]==0 for row,_ in rows)==19
                assert sum(row["field"].startswith("golomb_") and row["position"]==ac.SCAN[1] for row,_ in rows)==11
                tile,ledger=ac.entropy(rows)
                controls.append(dict(size=size,sign=sign,status="OK",dc_dequant=r["dequant"][0],symbols=len(rows),payload_bytes=ledger["payload_bytes"]))
            else:
                controls.append(dict(size=size,sign=sign,status="NONCONFORMING_ARITHMETIC"))
            q=[0]*1024;q[0]=sign*1023
            pure=ac.inverse_block(size,q,[128]*(size*size),0)
            assert pure["recon"]==[dc.clip(128+dc.dc(q[0],size),0,255)]*(size*size)
    for position,value in ((0,1024),(ac.SCAN[1],64),(1023,1),(0,1.5)):
        q=[0]*1024;q[position]=value
        reject(lambda:ac.try_inverse(64,q,[128]*4096,0))
        reject(lambda:ac.encode_txb(q,0,0,0,0,[[0]*3 for _ in range(3)],[0]*3,[[0]*3 for _ in range(3)],[0]*3,[]))
    # Simulate the precise E01 nonconforming-arithmetic status for mixed proposals,
    # exercise real candidate filtering and verify valid DC fallback.
    original=ac.inverse.inverse
    for size in (32,64):
        ac.inverse_basis.cache_clear()
        for position in ac.SCAN[1:]: ac.inverse_basis(size,position)
        src=bytes(24+(x*170)//size for y in range(size) for x in range(size));dst=bytearray(size*size)
        def injected(block):
            if any(block["coeff"][1:]):return {"status":"NONCONFORMING_ARITHMETIC"}
            return original(block)
        with patch.object(ac.inverse,"inverse",side_effect=injected):
            r=ac.encode_block(src,dst,size,0,0,size,0,(0 if size==64 else 1,0,0,0,[[0]*3 for _ in range(3)],[0]*3,[[0]*3 for _ in range(3)],[0]*3))
        assert r["rejected_mixed"]>0 and not any(r["coeff"][1:]) and bytes(dst)==bytes(r["recon"])
    def verify(name,ivf,recon):
        f=d/(name+".ivf");f.write_bytes(ivf)
        for exe,cmd,out in [
            ("aomdec",[b/"aomdec","--i420","--rawvideo","--threads=1","-o",d/(name+".aom.yuv"),f],d/(name+".aom.yuv")),
            ("dav1d",[b/"dav1d","-q","--threads","1","--strict","1","--muxer","yuv","-i",f,"-o",d/(name+".dav.yuv")],d/(name+".dav.yuv"))]:
            subprocess.run(list(map(str,cmd)),check=True,capture_output=True,timeout=20)
            assert out.read_bytes()==recon, name+" "+exe+" mismatch"
    rows=[]
    for name in ("dark-stripes","bright-fields","colored-ramp","detail"):
        raw=synthetic(name)
        v,y,l=ac.encode(raw);dv,dy,_=dc.encode(raw)
        verify(name+"-ac",v,y);verify(name+"-dc",dv,dy)
        def measure(v,y):
            sse=sum((a-b)**2 for a,b in zip(raw,y))
            return dict(bytes=len(v),sse=sse,cost=sse+128*8*len(v),ivf_sha256=sha(v),recon_sha256=sha(y))
        m=measure(v,y);c=measure(dv,dy)
        row=dict(case=name,input_sha256=sha(raw),ac=m,dc=c,dual_decode_exact=True,
                 max_dc=max(abs(p["dc_q"]) for f in l["frames"] for bl in f["blocks"] for p in bl["planes"]),
                 ac_blocks=sum(f["ac_improved_blocks"] for f in l["frames"]),
                 rejected_mixed=sum(p["rejected_mixed"] for f in l["frames"] for bl in f["blocks"] for p in bl["planes"]),
                 peak_frame_bitrate_bps=l["level"]["peak_frame_bitrate_bps"],
                 selected_diagnostic_route="F01" if m["cost"]<c["cost"] else "E02")
        rows.append(row);print(json.dumps(row),flush=True)
    report=dict(schema="gpu-av1-f01-dc-delta-v1",extreme_controls=controls,domain_rejections=8,
        injected_fallback_cases=2,rows=rows,lambda_sse_per_bit=128,
        decoder_sha256={x:sha((b/x).read_bytes()) for x in ("aomdec","dav1d")},
        limitation="developer synthetic holdout, not independent Oracle; no automatic route; no arbitrary-driver or normative Annex E proof")
    (d/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print(json.dumps(controls))
if __name__=="__main__": main()
