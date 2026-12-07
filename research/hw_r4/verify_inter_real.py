"""Fixed GLOBALMV native I/P diagnostic; independent Python reference.
Compare serial and continuous real codec outputs; no motion-search admission."""
import sys,struct,json,hashlib,subprocess,argparse,time
from pathlib import Path
from unittest.mock import patch
from verify_key_real import canonical,fields,sha,ROOT,ap,ac,NativeCPU,edge_pad,visible_pixels
from codec_aligned import codec
fields.update(is_inter=17,single_ref_p1=18,single_ref_p3=19,single_ref_p4=20,new_mv=21,zero_mv=22,txfm_split=23)
def main():
    p=argparse.ArgumentParser()
    for name in ("exe","native","input","prefix","bin-dir","out"):p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--width",type=int,required=True);p.add_argument("--height",type=int,required=True)
    a=p.parse_args();w,h=a.width,a.height;g=(w,h);hd=g==(1920,1080);inner=(1920,1088) if hd else g
    raw=a.input.read_bytes();assert sha(raw)==("0aed5919cdebf1fa70d13c9e126600ad67ef183c8e35a1d34f8050597a820daa" if hd else "b422499a5225796bcc20cc092c9c6fd1b9b71e52c5c79cbe62dcd068d5488b96")
    assert sha(a.native.read_bytes())=="3894789a975f48ff914d85ab224814a969fe97ee08d03e0e45373d7c7605cafe"
    frame=w*h*3//2
    source=[raw[i*frame:(i+1)*frame] for i in range(2)]
    if hd:source=[edge_pad(x,g) for x in source]
    def run(prefix,serial):
        return json.loads(subprocess.run([str(a.exe),str(a.native),str(a.input),str(w),str(h),str(prefix)]+(["serial"] if serial else []),check=True,capture_output=True,text=True,timeout=60).stdout)
    stats=run(a.prefix,False);serial_prefix=Path(str(a.prefix)+"-serial");serial=run(serial_prefix,True)
    def f(ext,prefix=a.prefix):return Path(str(prefix)+ext)
    for ext in (".ivf",".tile",".yuv",".ledger",".proposals"):
        assert f(ext).read_bytes()==f(ext,serial_prefix).read_bytes(),ext
    assert stats["runtime_jobs"]==stats["sb"] and stats["runtime_peak"]==4 and serial["runtime_jobs"]==0
    for k in ("sb","candidates","ac","prepared","conditional","reused","peak_payload"):assert stats[k]==serial[k]
    n=NativeCPU(a.native,inner,qindex=208,max_frames=4)
    start=time.perf_counter_ns()
    tile0,recon0,l0=ap.encode_frame(source[0],0,n,inner,intra_tx=True,visible_height=h if hd else None)
    if hd:recon0=edge_pad(visible_pixels(recon0),g)
    base_ac=n.calls["native_ac"]
    n.tx_numeric_reuse=dict(portfolios=0,requests=0,hits=0,misses=0,ac_avoided=0,ac_computed=0,peak_entries=0)
    n.tx_prune_stats=dict(portfolios=0,full_shapes=0,evaluated_shapes=0,root64=0,refined64=0)
    captured=[];proposals=bytearray();old=ac.entropy;prepare=ap.prepare_candidates;finish=ap.finish_candidates;seen=set();next_id=0
    def entropy(rows,*args,**kw):
        r=old(rows,*args,**kw);captured.extend(rows);return r
    def log(q,role,v):proposals.extend(struct.pack("<5i16h",q["x"],q["y"],q["n"],q["p"],role,*(v[pos] for pos in q["scan"])))
    def prep(*args,**kw):
        nonlocal next_id
        q=prepare(*args,**kw);q["native_test_id"]=next_id;next_id+=1
        log(q,0,q["anchor"])
        for v in q["vectors"]:log(q,1,v)
        return q
    def complete(n,q,values):
        choices=finish(n,q,values)
        if q["native_test_id"] not in seen:
            seen.add(q["native_test_id"])
            surviving=[q["anchor"]]+[v for v,o in zip(q["vectors"],values) if o["status"]=="OK" and sum((x-y)**2 for x,y in zip(q["src"],o["recon"]))<=q["err"]]
            if all(any(v) for v in surviving):
                assert any(not c["nonzero"] for c in choices);log(q,2,[0]*q["count"])
        return choices
    with patch.object(ac,"entropy",entropy),patch.object(ap,"prepare_candidates",prep),patch.object(ap,"finish_candidates",complete):
        tile,recon,l=ap.encode_frame(source[1],1,n,inner,reference=recon0,rd_zero=True,tx_select=2,visible_height=h if hd else None)
    elapsed=time.perf_counter_ns()-start
    if hd:recon0,recon=visible_pixels(recon0),visible_pixels(recon)
    packets=[ac.prior.obu(2,b"")+ac.prior.seq(g)[0]+ac.prior.header(208,intra_tx=True)[0]+tile0,ac.prior.obu(2,b"")+codec.inter.inter_header(208,tx_select=True)[0]+tile]
    ivf=struct.pack("<4sHH4sHHIIII",b"DKIF",0,32,b"AV01",w,h,30,1,2,0)+b"".join(struct.pack("<IQ",len(p),i)+p for i,p in enumerate(packets))
    expected=canonical(l,captured)
    for ext,data in ((".tile",tile),(".ivf",ivf),(".yuv",recon0+recon),(".ledger",expected),(".proposals",proposals)):
        got=f(ext).read_bytes()
        if got!=data:
            pos=next((i for i,(x,y) in enumerate(zip(got,data)) if x!=y),min(len(got),len(data)))
            raise AssertionError((ext,pos,len(got),len(data),got[max(0,pos-16):pos+24].hex(),data[max(0,pos-16):pos+24].hex()))
    assert stats["ac"]==n.calls["native_ac"]-base_ac and len(proposals)==52*stats["candidates"]
    assert next_id==stats["prepared"]+stats["conditional"] and stats["reused"]==n.tx_numeric_reuse["hits"] and len(seen)==next_id
    dec=[]
    for name,digest in (("aomdec","5244d38ac0611801c27ed972fffecfeb5fe1fde48636cc5df5035a10258c5e01"),("dav1d","f71f507db513c1e84ef78a287b6e6b08152cd03961a37e405b95ebe5eec08ce3")):
        exe=a.bin_dir/name;assert sha(exe.read_bytes())==digest
        output=f("."+name+".yuv");assert not output.exists()
        cmd=[str(exe),"--codec=av1","--rawvideo","--i420","--threads=1","-o",str(output),str(f(".ivf"))] if name=="aomdec" else [str(exe),"-i",str(f(".ivf")),"-o",str(output),"--threads","1","--muxer","yuv"]
        subprocess.run(cmd,check=True,capture_output=True,timeout=30)
        assert output.read_bytes()==recon0+recon
        dec.append(dict(name=name,sha256=digest,recon_sha256=sha(output.read_bytes())))
    report=dict(schema="hw-r4.n03.fixed-global-ip.v1",geometry=list(g),frames=2,exact=True,dual_decoder_exact=True,native=stats,serial=serial,reference_wall_ns=elapsed,reference_calls=n.calls,reference_ac_p=n.calls["native_ac"]-base_ac,tx_numeric_reuse=n.tx_numeric_reuse,tx_prune=n.tx_prune_stats,syntax_symbols=len(captured),canonical_bytes=len(expected),ivf_sha256=sha(ivf),recon_sha256=sha(recon0+recon),tile_sha256=sha(tile),canonical_sha256=sha(expected),proposal_sha256=sha(proposals),proposal_bytes=len(proposals),source_sha256=sha(raw[:2*frame]),algorithm_sha256=sha(a.native.read_bytes()),exe_sha256=sha(a.exe.read_bytes()),decoders=dec,scope="actual native I/P fixed GLOBALMV, coarse-error TX16 with numeric reuse. Continuous 4 in-flight SBs on one admitted CPU, real frame read leases, no motion-search parity or physical overlap/throughput acceptance")
    a.out.write_text(json.dumps(report,indent=2,sort_keys=True)+"\n");print(a.out.read_text())
if __name__=="__main__":main()
