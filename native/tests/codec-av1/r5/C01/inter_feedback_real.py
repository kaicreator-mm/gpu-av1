"""Scoped real I-P-P rate feedback and selected reference chain witness; optional fixed eight-picture comparison."""
from packet_feedback_real import *
def main():
    p=argparse.ArgumentParser()
    for k in ("repo","build","input","out"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--frames",type=int,choices=(3,8),default=3)
    p.add_argument("--policy",choices=("legacy","boundary"),required=True)
    a=p.parse_args();need(os.sched_getaffinity(0)=={0},"CPU0 scope")
    sys.path.insert(0,str(a.repo/"research/g06i"))
    from encode_cli import NativeCPU,build
    from codec_aligned import codec,timing
    from adaptive_partition import encode_frame
    import deblock
    import ac_wire as ac
    a.out.mkdir()
    raw=a.input.read_bytes();frame=640*384*3//2;need(len(raw)==a.frames*frame,"source extent")
    lib=C.CDLL(str((a.build/"libr5_entropy.so").resolve()))
    fn=bind(lib,"gav1_entropy_encode",[C.POINTER(Symbol),C.c_size_t,C.POINTER(C.c_uint16),C.c_size_t,C.POINTER(C.c_uint8),C.c_size_t,C.POINTER(C.c_size_t),C.POINTER(State)])
    rate=C.CDLL(str((a.build/"libr5_control.so").resolve()));P=C.c_void_p;U=C.c_uint32;L=C.c_uint64
    create=bind(rate,"gav1_r5_rate_create",[C.POINTER(Config),C.POINTER(P)])
    destroy=bind(rate,"gav1_r5_rate_destroy",[P],None)
    begin=bind(rate,"gav1_r5_rate_begin",[P,U,C.POINTER(Plan)])
    observe=bind(rate,"gav1_r5_rate_observe",[P,L,U,U,C.POINTER(Plan),C.POINTER(Decision)])
    commit=bind(rate,"gav1_r5_rate_commit",[P,C.POINTER(Decision)])
    get=bind(rate,"gav1_r5_rate_get",[P,C.POINTER(RateState)])
    original=ac.entropy;receipts=[];native,motion,cubin=build(a.out/"legacy-build",False,False);need(cubin is None,"CPU only")
    def entropy(rows,*args,**kw):
        expected,ledger=original([(dict(r),c) for r,c in rows],*args,**kw)
        tables=[];indices={};syms=[]
        for r,c in rows:
            key=tuple(c)
            if key not in indices:indices[key]=len(tables);tables.extend(key)
            syms.append(Symbol(indices[key],len(c),r["symbol"]))
        ss=(Symbol*len(syms))(*syms);cdf=(C.c_uint16*len(tables))(*tables);cap=(15+13*len(syms)+7)//8;out=(C.c_uint8*cap)();written=C.c_size_t();states=(State*len(syms))()
        need(fn(ss,len(syms),cdf,len(tables),out,cap,C.byref(written),states)==0,"native entropy")
        payload=bytes(out[:written.value]);obu=ac.prior.obu(4,payload);need(obu==expected,"reference payload mismatch")
        for (r,_),z,oracle in zip(rows,states,ledger["symbols"]):
            r.update(renorm=z.renorm,range=z.range,loaded_bits=z.loaded_bits,replay_value=z.replay_value);need(r==oracle,"native state")
        receipts.append(dict(symbols=len(syms),payload_bytes=written.value,payload_sha256=sha(payload)))
        return obu,ledger
    geometry=(640,384);levels=deblock.config(0,0,0)
    seq,_=codec.prior.seq(geometry,False,False)
    sessions=[];all_trials=0
    # Fixed 300/600 kbps, 3 or 8 retained frames;
    # no speculative cross-frame cache, no filters or motion search.
    for target in (300000,600000):
        cfg=Config(C.sizeof(Config),target,target*2,target,160);s=P();need(create(C.byref(cfg),C.byref(s))==0,"controller create")
        chain=codec.inter.ReferenceChain(geometry);packets=[];related=[];keys=[];recon=[];decisions=[];total=0
        try:
            for i in range(a.frames):
                key=i%4==0;source=raw[i*frame:(i+1)*frame]
                reference=None if key else chain.get(i,chain.generation)
                ref_hash=None if key else sha(reference)
                # Each speculative candidate starts with identical committed
                # reconstruction and fresh native instance/context.
                # A positive measured luma-change index, bounded to the existing ABI.
                complexity=128 if key else max(1,min(1024,32+sum(abs(x-y) for x,y in zip(source[:640*384:16],raw[(i-1)*frame:(i-1)*frame+640*384:16]))//1920))
                plan=Plan();need(begin(s,complexity,C.byref(plan))==0,"begin")
                trials=[];candidates={}
                while True:
                    q=plan.qindex;need(q not in candidates and len(trials)<3,"trial bound")
                    before=len(receipts);n=NativeCPU(native,geometry,qindex=q,max_frames=8)
                    with patch.object(ac,"entropy",entropy):
                        if key:
                            tile,y,l=encode_frame(source,i,n,geometry,intra_tx=True)
                            hdr,_=codec.prior.header(q,levels,None,None,True)
                        else:
                            tile,y,l=encode_frame(source,i,n,geometry,reference=reference,rd_zero=True)
                            hdr,_=codec.inter.inter_header(q,levels,False,None,None)
                    need(len(receipts)==before+1 and len(y)==frame,"actual candidate")
                    if not key:need(l["reference_sha256"]==ref_hash and chain.get(i,chain.generation)==reference,"speculation reference identity")
                    need(chain.next_index==i,"no speculative publication")
                    packet=codec.prior.obu(2,b"")+(seq if key else b"")+hdr+tile
                    rel=len(hdr)+len(tile);timing(geometry,packets+[packet],related+[rel],keys+[key])
                    bits=len(packet)*8;candidates[q]=(packet,rel,y)
                    row=dict(qindex=q,bits=bits,reference_sha256=ref_hash,recon_sha256=sha(y),packet_sha256=sha(packet),entropy=receipts[-1])
                    trials.append(row);all_trials+=1
                    nxt=Plan();d=Decision();status=observe(s,plan.token,q,bits,C.byref(nxt),C.byref(d))
                    if status==4:plan=nxt;continue
                    need(status==0,"no feasible packet")
                    selected,rel,y=candidates[d.qindex];need(len(selected)*8==d.bits,"selected packet bits")
                    # No candidate updates the chain; selected packet only.
                    need(commit(s,C.byref(d))==0,"commit rate");slots=chain.publish(i,key,y)
                    packets.append(selected);related.append(rel);keys.append(key);recon.append(y)
                    v=RateState();need(get(s,C.byref(v))==0,"state");total+=d.bits
                    need(v.bits==total and v.frames==i+1 and v.fullness<=cfg.buffer_bits and v.fullness+v.drained_bits==cfg.initial_fullness+v.bits,"buffer accounting")
                    result=dict(frame=i,key=key,complexity=complexity,reference_sha256=ref_hash,selected_q=d.qindex,bits=d.bits,budget=plan.budget_bits,fullness=v.fullness,slots=slots,recon_sha256=sha(y),trials=trials)
                    decisions.append(result);print("C01_INTER_FRAME",json.dumps(dict(target=target,**result),sort_keys=True),flush=True);break
            need(chain.next_index==a.frames and len(packets)==a.frames,"committed extent")
            data=struct.pack("<4sHH4sHHIIII",b"DKIF",0,32,b"AV01",640,384,30,1,a.frames,0)+b"".join(struct.pack("<IQ",len(p),i)+p for i,p in enumerate(packets))
            ivf=a.out/f"selected-{target}.ivf";ivf.write_bytes(data);expected=b"".join(recon)
            for decoder in ("libdav1d","libaom-av1"):
                got=subprocess.check_output(["ffmpeg","-v","error","-threads","1","-c:v",decoder,"-i",str(ivf),"-frames:v",str(a.frames),"-pix_fmt","yuv420p","-f","rawvideo","-"],timeout=20)
                need(got==expected,"selected inter decoder mismatch "+decoder)
            result=dict(target_bps=target,actual_bits=total,frames=a.frames,decisions=decisions,ivf_sha256=sha(data),recon_sha256=sha(expected),dual_decoder=True,distinct_q=len({d["selected_q"] for d in decisions}))
            sessions.append(result);print("C01_INTER_SESSION",json.dumps({k:v for k,v in result.items() if k!="decisions"},sort_keys=True),flush=True)
        finally:destroy(s)
    report=dict(scope="retained historical bounded I-P-P(-P) groups, isolated reference trials, CPU native entropy, no product qualification",policy=a.policy,input_sha256=sha(raw),sessions=sessions,trials=all_trials,symbols=sum(x["symbols"] for x in receipts))
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("C01_INTER_PASS",all_trials,"actual trials",report["symbols"],"symbols",len(sessions),"sessions",flush=True)
if __name__=="__main__":main()
