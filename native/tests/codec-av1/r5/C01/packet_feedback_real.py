"""Bounded local real packet pilot: two retained historical independently coded key pictures,
native arithmetic tile payload, actual IVF packet bits, three target sessions.
No external encoder, product throughput, or rate attainment claim."""
import argparse,ctypes as C,hashlib,json,os,struct,subprocess,sys
from pathlib import Path
from unittest.mock import patch
def need(b,msg):
    if not b:raise RuntimeError(msg)
def sha(b):return hashlib.sha256(b).hexdigest()
class Symbol(C.Structure):_fields_=[("offset",C.c_uint32),("alphabet",C.c_uint16),("symbol",C.c_uint16)]
class State(C.Structure):_fields_=[("loaded_bits",C.c_uint32),("range",C.c_uint16),("replay_value",C.c_uint16),("renorm",C.c_uint8)]
class Config(C.Structure):_fields_=[(k,C.c_uint32) for k in ("struct_size","target_bps","buffer_bits","initial_fullness","initial_qindex")]
class Plan(C.Structure):_fields_=[("token",C.c_uint64)]+[(k,C.c_uint32) for k in ("qindex","budget_bits","room_bits","trial")]
class Decision(C.Structure):_fields_=[("token",C.c_uint64)]+[(k,C.c_uint32) for k in ("qindex","bits","trial_count")]
class RateState(C.Structure):_fields_=[(k,C.c_uint64) for k in ("frames","bits","drained_bits","underflow_bits")]+[(k,C.c_uint32) for k in ("fullness","qindex","complexity","pending")]
def bind(lib,name,args,ret=C.c_int):
    f=getattr(lib,name);f.argtypes=args;f.restype=ret;return f
def main():
    p=argparse.ArgumentParser()
    for k in ("repo","build","input","out"):p.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args();need(os.sched_getaffinity(0)=={0},"CPU0 scope")
    sys.path.insert(0,str(a.repo/"research/g06i"))
    from encode_cli import NativeCPU,execute,build
    import ac_wire as ac
    a.out.mkdir()
    raw=a.input.read_bytes();frame=640*384*3//2;need(len(raw)==2*frame,"two source frames")
    lib=C.CDLL(str((a.build/"libr5_entropy.so").resolve()))
    fn=bind(lib,"gav1_entropy_encode",[C.POINTER(Symbol),C.c_size_t,C.POINTER(C.c_uint16),C.c_size_t,C.POINTER(C.c_uint8),C.c_size_t,C.POINTER(C.c_size_t),C.POINTER(State)])
    rate=C.CDLL(str((a.build/"libr5_control.so").resolve()));P=C.c_void_p;U=C.c_uint32;L=C.c_uint64
    create=bind(rate,"gav1_r5_rate_create",[C.POINTER(Config),C.POINTER(P)])
    destroy=bind(rate,"gav1_r5_rate_destroy",[P],None)
    begin=bind(rate,"gav1_r5_rate_begin",[P,U,C.POINTER(Plan)])
    observe=bind(rate,"gav1_r5_rate_observe",[P,L,U,U,C.POINTER(Plan),C.POINTER(Decision)])
    commit=bind(rate,"gav1_r5_rate_commit",[P,C.POINTER(Decision)])
    get=bind(rate,"gav1_r5_rate_get",[P,C.POINTER(RateState)])
    original=ac.entropy;receipts=[];cache={};native,motion,cubin=build(a.out/"legacy-build",False,False);need(cubin is None,"CPU only")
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
    def encode(q):
        if q in cache:return cache[q]
        before=len(receipts)
        with patch.object(ac,"entropy",entropy):
            v,y,_,_=execute(raw,(0,1),NativeCPU(native,(640,384),qindex=q,max_frames=4),motion,adaptive=True,intra_tx=True,rd_zero=True)
        need(len(receipts)==before+2 and v[:4]==b"DKIF" and len(y)==len(raw),"native key packet scope")
        packets=[];offset=32
        for i in range(2):
            n,pts=struct.unpack_from("<IQ",v,offset);need(n>0 and pts==i and offset+12+n<=len(v),"IVF packet extent");packets.append(v[offset:offset+12+n]);offset+=12+n
        need(offset==len(v),"IVF exact extent")
        ivf=a.out/f"q{q}.ivf";ivf.write_bytes(v)
        for decoder in ("libdav1d","libaom-av1"):
            got=subprocess.check_output(["ffmpeg","-v","error","-threads","1","-c:v",decoder,"-i",str(ivf),"-frames:v","2","-pix_fmt","yuv420p","-f","rawvideo","-"],timeout=20)
            need(got==y,"decoder reconstruction mismatch "+decoder)
        row=dict(qindex=q,bits=[(len(x)-12)*8 for x in packets],ivf_sha256=sha(v),recon_sha256=sha(y),entropy=receipts[before:],dual_decoder=True)
        cache[q]=(row,v[:32],packets,y);print("C01_PACKET",json.dumps(row,sort_keys=True),flush=True);return cache[q]
    sessions=[]
    # Fixed three comparison Q points, then controller-requested trials
    # (at most three per target; cache exact same input/context).
    for q in (128,160,240):encode(q)
    for target in (300000,600000,1200000):
        cfg=Config(C.sizeof(Config),target,target*2,target,160);s=P();need(create(C.byref(cfg),C.byref(s))==0,"controller create")
        try:
            selected=[];recon=[];header=None;decisions=[];total=0
            for frame_id in range(2):
                plan=Plan();need(begin(s,128,C.byref(plan))==0,"controller begin");trials=[]
                while True:
                    row,_,_,_=encode(plan.qindex);bits=row["bits"][frame_id];trials.append(dict(qindex=plan.qindex,bits=bits))
                    nxt=Plan();d=Decision();status=observe(s,plan.token,plan.qindex,bits,C.byref(nxt),C.byref(d))
                    if status==4:plan=nxt;need(len(trials)<3,"bounded trial");continue
                    need(status==0,"no feasible packet")
                    row,hdr,packets,y=encode(d.qindex);need(row["bits"][frame_id]==d.bits,"selected packet")
                    if header is None:header=hdr
                    need(header==hdr,"IVF profile")
                    selected.append(packets[frame_id]);recon.append(y[frame_id*frame:(frame_id+1)*frame])
                    need(commit(s,C.byref(d))==0,"controller commit");v=RateState();need(get(s,C.byref(v))==0,"state");total+=d.bits
                    need(v.bits==total and v.frames==frame_id+1 and v.fullness<=cfg.buffer_bits and v.fullness+v.drained_bits==cfg.initial_fullness+v.bits,"actual packet accounting")
                    decisions.append(dict(frame=frame_id,budget=plan.budget_bits,selected_q=d.qindex,actual_bits=d.bits,fullness=v.fullness,trials=trials));break
            ivf=a.out/f"selected-{target}.ivf";data=header+b"".join(selected);ivf.write_bytes(data);expected=b"".join(recon)
            for decoder in ("libdav1d","libaom-av1"):
                got=subprocess.check_output(["ffmpeg","-v","error","-threads","1","-c:v",decoder,"-i",str(ivf),"-frames:v","2","-pix_fmt","yuv420p","-f","rawvideo","-"],timeout=20)
                need(got==expected,"selected stream decoder mismatch "+decoder)
            result=dict(target_bps=target,actual_bits=total,frames=2,decisions=decisions,ivf_sha256=sha(data),recon_sha256=sha(expected),dual_decoder=True);sessions.append(result);print("C01_FEEDBACK",json.dumps(result,sort_keys=True),flush=True)
        finally:destroy(s)
    report=dict(scope="two retained historical independently coded key pictures; actual native arithmetic tile payload; no product or rate attainment claim",input_sha256=sha(raw),packets=[v[0] for v in cache.values()],sessions=sessions)
    (a.out/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
    print("C01_PACKET_PASS",len(cache),"distinct encodes",len(sessions),"sessions",flush=True)
if __name__=="__main__":main()
