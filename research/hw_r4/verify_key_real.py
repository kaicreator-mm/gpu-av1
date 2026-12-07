"""Independent reference and fresh dual decode of actual C++ key packets."""
import sys,struct,json,hashlib,subprocess,argparse,time
from pathlib import Path
from unittest.mock import patch
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"research/g06i"))
from encode_cli import NativeCPU
import adaptive_partition as ap,ac_wire as ac
from codec_aligned import edge_pad,visible_pixels
sha=lambda b:hashlib.sha256(b).hexdigest()
fields={s:i for i,s in enumerate(("all_zero","inter_tx_type","eob_pt_1024","eob_extra","eob_extra_bit","coeff_base_eob","coeff_base","coeff_br","dc_sign","sign_bit","golomb_length_bit","golomb_data_bit","partition","skip","y_mode","uv_mode","tx_depth"))}
fields["eob_pt_256"]=2
def canonical(l,rows):
    b=bytearray()
    def put(fmt,*a):b.extend(struct.pack("<"+fmt,*a))
    for sb in l["blocks"]:
        put("HHBB",sb["x"],sb["y"],len(sb["costs"]),sb["split"])
        for rd,bits,sse,_ in sb["costs"]:put("ddQ",rd,bits,sse)
        dec=bytearray()
        for leaf in sb["leaves"]:
            dec.extend(struct.pack("<HHHB",leaf["x"]//32,leaf["y"]//32,leaf["size"],leaf["skip"]))
            for p in leaf["planes"]:
                split="transforms" in p
                key=[]
                for tx in p["transforms"] if split else [p]:
                    sparse=dict(tx["nonzero"])
                    key.extend(sparse.get(k,0) for k in sorted(ac.scan_for(tx["size"])))
                dec.extend(struct.pack("<QQBiH",p["sse"],p["sse_dc"],split,p["dc_q"],len(key)))
                dec.extend(struct.pack("<"+"h"*len(key),*key))
        put("I",len(dec));b.extend(dec)
    put("I",len(rows))
    for r,cdf in rows:
        put("9iH",fields[r["field"]],r["x"],r["y"],r["plane"],r["context"],r["symbol"],r["scan_ordinal"],r["position"],r["level"],len(cdf))
        put("H"*len(cdf),*cdf);put("IHHB",r["loaded_bits"],r["range"],r["replay_value"],r["renorm"])
    return bytes(b)
def main():
    p=argparse.ArgumentParser()
    for name in ("exe","native","input","prefix","bin-dir","out"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--width",type=int,required=True);p.add_argument("--height",type=int,required=True)
    a=p.parse_args();w,h=a.width,a.height;g=(w,h);hd=g==(1920,1080);inner=(1920,1088) if hd else g
    raw=a.input.read_bytes();assert sha(raw)==("0aed5919cdebf1fa70d13c9e126600ad67ef183c8e35a1d34f8050597a820daa" if hd else "b422499a5225796bcc20cc092c9c6fd1b9b71e52c5c79cbe62dcd068d5488b96")
    assert sha(a.native.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe"
    frame=raw[:w*h*3//2];source=edge_pad(frame,g) if hd else frame
    result=subprocess.run([str(a.exe),str(a.native),str(a.input),str(w),str(h),str(a.prefix)],check=True,capture_output=True,text=True,timeout=60);stats=json.loads(result.stdout)
    captured=[];proposals=bytearray();old=ac.entropy;prepare=ap.prepare_candidates;finish=ap.finish_candidates
    def entropy(rows,*args,**kwargs):
        result=old(rows,*args,**kwargs);captured.extend(rows);return result
    def log(q,role,v):
        proposals.extend(struct.pack("<6i16h",q["x"],q["y"],q["n"],q["p"],q["prediction"][0],role,*(v[pos] for pos in q["scan"])))
    def prep(*a,**kw):
        q=prepare(*a,**kw)
        log(q,0,q["anchor"])
        for v in q["vectors"]:log(q,1,v)
        return q
    def complete(n,q,values):
        choices=finish(n,q,values)
        if q["rd_zero"]:
            # Log the extra zero only if it was actually generated rather
            # than already present among the surviving anchor/AC choices.
            surviving=[q["anchor"]]+[v for v,o in zip(q["vectors"],values) if o["status"]=="OK" and sum((x-y)**2 for x,y in zip(q["src"],o["recon"]))<=q["err"]]
            if all(any(v) for v in surviving):
                assert any(not c["nonzero"] for c in choices);log(q,2,[0]*q["count"])
        return choices
    start=time.perf_counter_ns()
    with patch.object(ac,"entropy",entropy),patch.object(ap,"prepare_candidates",prep),patch.object(ap,"finish_candidates",complete):
        n=NativeCPU(a.native,inner,qindex=208,max_frames=4)
        tile,recon,l=ap.encode_frame(source,0,n,inner,intra_tx=True,visible_height=h if hd else None)
    ref_ns=time.perf_counter_ns()-start
    if hd:recon=visible_pixels(recon)
    packet=ac.prior.obu(2,b"")+ac.prior.seq(g)[0]+ac.prior.header(208,intra_tx=True)[0]+tile
    ivf=struct.pack("<4sHH4sHHIIII",b"DKIF",0,32,b"AV01",w,h,30,1,1,0)+struct.pack("<IQ",len(packet),0)+packet
    expect=canonical(l,captured)
    def f(ext):return Path(str(a.prefix)+ext)
    for ext,data in ((".tile",tile),(".ivf",ivf),(".yuv",recon),(".ledger",expect),(".proposals",proposals)):
        got=f(ext).read_bytes()
        if got!=data:
            pos=next((i for i,(x,y) in enumerate(zip(got,data)) if x!=y),min(len(got),len(data)))
            raise AssertionError((ext,pos,len(got),len(data),got[max(0,pos-16):pos+24].hex(),data[max(0,pos-16):pos+24].hex()))
    assert stats["ac"]==n.calls["native_ac"] and len(proposals)==56*stats["candidates"]
    dec=[]
    for name,digest in (("aomdec","5244d38ac0611801c27ed972fffecfeb5fe1fde48636cc5df5035a10258c5e01"),("dav1d","f71f507db513c1e84ef78a287b6e6b08152cd03961a37e405b95ebe5eec08ce3")):
        exe=a.bin_dir/name;assert sha(exe.read_bytes())==digest
        output=f("."+name+".yuv");assert not output.exists()
        cmd=[str(exe),"--codec=av1","--rawvideo","--i420","--threads=1","-o",str(output),str(f(".ivf"))] if name=="aomdec" else [str(exe),"-i",str(f(".ivf")),"-o",str(output),"--threads","1","--muxer","yuv"]
        subprocess.run(cmd,check=True,capture_output=True,timeout=30)
        assert output.read_bytes()==recon
        dec.append(dict(name=name,sha256=digest,recon_sha256=sha(output.read_bytes())))
    if hd:
        # First native key packet and visible recon also exact archived R3 output.
        old=(ROOT/"research/hw_r3/results/p03/async11/output.ivf").read_bytes()
        size=struct.unpack_from("<I",old,32)[0];assert old[44:44+size]==packet
    report=dict(schema="hw-r4.n02.native-key.v1",geometry=list(g),exact=True,dual_decoder_exact=True,native=stats,reference_wall_ns=ref_ns,reference_calls=n.calls,syntax_symbols=len(captured),canonical_bytes=len(expect),ivf_sha256=sha(ivf),recon_sha256=sha(recon),tile_sha256=sha(tile),canonical_sha256=sha(expect),proposal_sha256=sha(proposals),proposal_bytes=len(proposals),source_sha256=sha(frame),algorithm_sha256=sha(a.native.read_bytes()),exe_sha256=sha(a.exe.read_bytes()),decoders=dec,scope="one real native key-frame diagnostic, pinned existing scalar native numeric library, exact selected decisions/trial costs/syntax+CDF/arithmetic replay/full packet and recon, fresh dual decode; no P frame or mixed performance qualification")
    a.out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n");print(a.out.read_text())
if __name__=="__main__":main()
