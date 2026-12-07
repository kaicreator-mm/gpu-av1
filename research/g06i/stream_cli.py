#!/usr/bin/env python3
"""File-streamed bounded-GOP YUV420 encoder. Not an unbounded live GOP.
All state across groups is bounded, IVF timestamps and decoder model global.
"""
import argparse,hashlib,json,os,struct,tempfile,shutil,time,signal
from collections import deque
from fractions import Fraction as Q
from pathlib import Path
from encode_cli import build,execute,NativeCPU,PROFILES,need,sha,guard,bounded_gpu
import check_wire
from rate_control import RateControl
from rate_search import BoundedSearch

class Timing:
    def __init__(self,geometry):
        w,h=geometry;decode,self.bitrate,self.ratio,_=PROFILES[geometry]
        self.T=Q(w*h,decode);self.unc=w*h*15//8
        self.removal=Q(7,9)-self.T;self.arrival=Q(0)
        self.index=0;self.slots=[None]*8;self.player={};self.pending=deque();self.pending_bits=0
        self.peak_pool=0;self.peak_buffer_upper=0;self.waits=0
    def packet(self,size,related,key):
        i=self.index
        need(size<=self.bitrate//240 and related>128 and Q(self.unc,related-128)>=self.ratio,"global packet/CR")
        removal=self.removal+self.T
        refs={s for s in self.slots if s is not None}
        def expire(t):
            for f in list(self.player):
                if self.player[f]<=t:del self.player[f]
        expire(removal)
        while len(refs|set(self.player))>=10:
            future=[p for f,p in self.player.items() if f not in refs]
            need(future,"no future free buffer")
            removal=min(future);expire(removal);self.waits+=1
        pool=len(refs|set(self.player))+1;self.peak_pool=max(self.peak_pool,pool)
        presentation=Q(7,9)+self.T+Q(i,30)
        first=max(self.arrival,removal-1);last=first+Q(size*8,self.bitrate)
        need(last<=removal and removal+self.T<=presentation,"global arrival/display")
        while self.pending and self.pending[0][0]<=first:
            _,b=self.pending.popleft();self.pending_bits-=b
        # Conservative upper bound: count full DFGs pending at first arrival
        # plus the entire new packet, even if some are removed during arrival.
        upper=self.pending_bits+size*8
        need(upper<=self.bitrate,"global smoothing buffer upper bound")
        self.peak_buffer_upper=max(self.peak_buffer_upper,upper)
        self.pending.append((removal,size*8));self.pending_bits+=size*8
        if key:self.slots=[i]*8
        else:
            need(i>0 and self.slots[0]==i-1,"global LAST")
            self.slots[0]=i
        self.player[i]=presentation;self.index+=1;self.removal=removal;self.arrival=last
    def receipt(self):
        return dict(frames=self.index,peak_pool=self.peak_pool,buffer_waits=self.waits,
                    peak_buffer_bits_upper=self.peak_buffer_upper,last_removal=str(self.removal))

def groups(n,gop):
    need(type(n) is int and n>=2 and type(gop) is int and gop>=3,"group shape")
    while n:
        k=min(gop,n)
        if n-k==1:k-=1
        need(2<=k<=gop,"short group")
        yield k;n-=k

def native_stream_profile(geometry,adaptive,adaptive_inter,directional,half,partition_motion,deblock_level,deblock_chroma,deblock_sharpness,cdef_params,restoration,target_bps):
    """Native adaptive stream reuses admitted fixed-Q unfiltered closed GOPs."""
    if geometry==(1920,1080) and (adaptive or adaptive_inter):
        need(adaptive and adaptive_inter and not directional and (not half or partition_motion) and not any((deblock_level,deblock_chroma,deblock_sharpness)) and cdef_params is None and restoration is None and target_bps is None,"native adaptive stream requires fixed-Q unfiltered key/inter")

def stream(input_path,out_dir,geometry,gop,native,motion,cubin=None,batch=False,radius=16,rd_zero=False,directional=False,target_bps=None,half=False,adaptive=False,adaptive_inter=False,deblock_level=0,deblock_chroma=0,deblock_sharpness=0,partition_motion=False,tx_select=False,cdef_params=None,restoration=None,intra_tx=False,gpu_adaptive=False,rate_mode="feedback"):
    need(not gpu_adaptive or (cubin is not None and adaptive and adaptive_inter and not batch),"adaptive GPU requires GPU and adaptive key/inter; excludes fixed batch")
    need(not batch or cubin is not None,"GPU residual requires compiled GPU backend")
    need(not adaptive or not directional,"adaptive key partition requires DC intra")
    need(not adaptive_inter or ((cubin is None or gpu_adaptive) and (not half or partition_motion)),"adaptive inter requires aligned adaptive backend")
    need(not partition_motion or adaptive_inter,"partition motion requires adaptive inter")
    need(not intra_tx or adaptive,"intra TX requires adaptive key")
    need(not tx_select or adaptive_inter,"TX select requires adaptive inter")
    need(tx_select in (False,True,2),"TX select profile")
    native_stream_profile(geometry,adaptive,adaptive_inter,directional,half,partition_motion,deblock_level,deblock_chroma,deblock_sharpness,cdef_params,restoration,target_bps)
    from cdef import mode as cdef_config
    cdef_params=cdef_config(cdef_params)
    need(cdef_params is None or (adaptive and adaptive_inter and (cubin is None or gpu_adaptive)),"CDEF requires aligned adaptive key/inter")
    from restoration_wire import config as lr_config
    restoration=lr_config(restoration)
    need(restoration is None or (adaptive and adaptive_inter and (cubin is None or gpu_adaptive)),"Wiener requires aligned adaptive key/inter")
    from deblock import config
    levels=config(deblock_level,deblock_chroma,deblock_sharpness)
    frame=geometry[0]*geometry[1]*3//2;size=input_path.stat().st_size
    count=size//frame
    need(size%frame==0 and 2<=count<=0xffffffff,"raw frame count")
    need(3<=gop<=PROFILES[geometry][3],"GOP cap")
    need(not out_dir.exists(),"fresh output directory")
    need(rate_mode in ("feedback","bounded-search") and (rate_mode=="feedback" or target_bps is not None),"rate mode")
    initial_q=native.qindex
    rc=(BoundedSearch(target_bps,initial_q,count) if rate_mode=="bounded-search" else RateControl(target_bps,initial_q)) if target_bps is not None else None
    need(rc is None or rc.target<=PROFILES[geometry][1],"target exceeds level bitrate")
    out_dir.parent.mkdir(parents=True,exist_ok=True)
    temp=Path(tempfile.mkdtemp(prefix=".gpu-av1-stream-",dir=out_dir.parent))
    state=Timing(geometry);ih=hashlib.sha256();vh=hashlib.sha256();rh=hashlib.sha256();start=time.perf_counter();number=0
    try:
        with input_path.open("rb") as src,(temp/"output.ivf").open("wb") as out,(temp/"recon.yuv").open("wb") as recon,(temp/"groups.jsonl").open("w") as log:
            header=struct.pack("<4sHH4sHHIIII",b"DKIF",0,32,b"AV01",*geometry,30,1,count,0)
            out.write(header);vh.update(header)
            for k in groups(count,gop):
                raw=src.read(k*frame);need(len(raw)==k*frame,"input truncated")
                ih.update(raw)
                if cubin is not None:
                    if number:time.sleep(2)
                    from physical_frontier_check import idle
                    idle()
                calls_before=dict(getattr(native,"calls",{}))
                trials=[];attempts=[];best=None;feedback=None
                if rate_mode=="bounded-search":
                    while True:
                        qindex=rc.proposal(k,attempts)
                        if qindex is None:break
                        # The first trial already passed the group idle guard.
                        # Later trials retire a context just like later GOPs.
                        if cubin is not None and attempts:
                            time.sleep(2)
                            guard.gpu_snapshot()
                        native.set_quantizer(qindex)
                        v,y,l,m=execute(raw,(0,),native,motion,cubin,batch=batch,visible_geometry=geometry,radius=radius,rd_zero=rd_zero,directional=directional,half=half,adaptive=adaptive,adaptive_inter=adaptive_inter,deblock_level=deblock_level,deblock_chroma=deblock_chroma,deblock_sharpness=deblock_sharpness,partition_motion=partition_motion,tx_select=tx_select,cdef_params=cdef_params,restoration=restoration,intra_tx=intra_tx,gpu_adaptive=gpu_adaptive)
                        bits=(len(v)-32)*8
                        attempts.append((qindex,bits));trials.append(dict(qindex=qindex,bits=bits,ivf_sha256=sha(v),recon_sha256=sha(y),metrics=m))
                        rank=(abs(bits-rc.budget(k)),qindex)
                        if best is None or rank<best[0]:best=(rank,v,y,l,m)
                    feedback=rc.choose(k,attempts);qindex=feedback["qindex"];_,v,y,l,m=best
                    native.set_quantizer(qindex)
                else:
                    if rc:native.set_quantizer(rc.q)
                    qindex=native.qindex
                    v,y,l,m=execute(raw,(0,),native,motion,cubin,batch=batch,visible_geometry=geometry,radius=radius,rd_zero=rd_zero,directional=directional,half=half,adaptive=adaptive,adaptive_inter=adaptive_inter,deblock_level=deblock_level,deblock_chroma=deblock_chroma,deblock_sharpness=deblock_sharpness,partition_motion=partition_motion,tx_select=tx_select,cdef_params=cdef_params,restoration=restoration,intra_tx=intra_tx,gpu_adaptive=gpu_adaptive)
                group_bits=0
                need(len(y)==k*frame,"GOP reconstruction")
                pos=32
                for i in range(k):
                    n,pts=struct.unpack_from("<IQ",v,pos);pos+=12
                    need(pts==i and pos+n<=len(v),"GOP packet");packet=v[pos:pos+n];pos+=n
                    obs=check_wire.obu(packet)
                    need([o[0] for o in obs]==([2,1,3,4] if i==0 else [2,3,4]),"GOP actual OBU")
                    if i==0:check_wire.seq(obs[1][1],geometry,cdef_params is not None,restoration is not None)
                    key=check_wire.hdr(obs[-2][1],qindex,levels,tx_select,cdef_params,restoration=restoration,intra_tx=intra_tx)==0
                    need(key==(i==0),"closed GOP")
                    stamp=state.index;state.packet(n,sum(o[2] for o in obs if o[0] in (3,4,5,6)),key)
                    data=struct.pack("<IQ",n,stamp)+packet;out.write(data);vh.update(data);group_bits+=8*len(data)
                need(pos==len(v),"trailing GOP bytes")
                recon.write(y);rh.update(y)
                if rate_mode=="bounded-search":need(feedback["actual_bits"]==group_bits,"selected actual bits")
                else:feedback=rc.update(group_bits,k) if rc else None
                log.write(json.dumps(dict(**({"rate_trials":trials} if rate_mode=="bounded-search" else {}),qindex=qindex,rate_control=feedback,group=number,frames=k,first=state.index-k,metrics=m,
                    ivf_sha256=sha(v),recon_sha256=sha(y),ledger_sha256=sha(json.dumps(l,sort_keys=True,separators=(",",":")).encode()),native_calls={k:native.calls[k]-value for k,value in calls_before.items()},timing=state.receipt()))+"\n");log.flush()
                number+=1
                print("GOP",number,"frames",state.index,"/",count,flush=True)
            need(src.read(1)==b"" and state.index==count,"input changed")
        report=dict(**({"gpu_adaptive":True} if gpu_adaptive else {}),**({"intra_tx":True} if intra_tx else {}),**({"wiener":restoration} if restoration is not None else {}),**({"cdef":cdef_params} if cdef_params is not None else {}),schema="gpu-av1-file-stream-v1",geometry=geometry,frames=count,groups=number,gop=gop,partition_motion=partition_motion,**({"tx_select":True,**({"tx16":True} if tx_select==2 else {})} if tx_select else {}),deblock=levels,adaptive_inter=adaptive_inter,adaptive_partition=adaptive,half_pel=half,radius=radius,rd_zero=rd_zero,directional=directional,
            input_sha256=ih.hexdigest(),ivf_sha256=vh.hexdigest(),recon_sha256=rh.hexdigest(),
            wall_ms=(time.perf_counter()-start)*1000,level=state.receipt(),
            target_bps=target_bps,**({"rate_mode":rate_mode,"initial_qindex":initial_q} if rate_mode=="bounded-search" else {}),scope="bounded closed GOP file stream, repeated sequence header, global 30fps IVF timestamps and conservative resource-availability model; not open-GOP/live")
        (temp/"report.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
        os.rename(temp,out_dir)
        return report
    except BaseException:
        shutil.rmtree(temp,ignore_errors=True);raise

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--input",type=Path,required=True);p.add_argument("--out-dir",type=Path,required=True)
    p.add_argument("--geometry",choices=("640x384","1920x1080","1920x1088"),required=True)
    p.add_argument("--deblock-level",type=int,choices=range(64),default=0);p.add_argument("--deblock-chroma",type=int,choices=range(64),default=0);p.add_argument("--deblock-sharpness",type=int,choices=range(8),default=0);cg=p.add_mutually_exclusive_group();cg.add_argument("--cdef",type=int,nargs=5,metavar=("DAMP","Y_PRI","Y_SEC","UV_PRI","UV_SEC"));cg.add_argument("--cdef-auto",action="store_true");wg=p.add_mutually_exclusive_group();wg.add_argument("--wiener",type=int,choices=range(1,47));wg.add_argument("--wiener-auto",action="store_true");wg.add_argument("--restoration-auto",action="store_true");wg.add_argument("--sgr-full",nargs=3,type=int,metavar=("SET","XQD0","XQD1"));wg.add_argument("--sgr",nargs=2,type=int,metavar=("SET","XQD"));wg.add_argument("--wiener-yuv",nargs=18,type=int,metavar="COEFF");wg.add_argument("--wiener-2d",nargs=6,type=int,metavar=("V0","V1","V2","H0","H1","H2"));p.add_argument("--intra-tx",action="store_true");p.add_argument("--tx-select",action="store_true");p.add_argument("--tx16",action="store_true");p.add_argument("--partition-motion",action="store_true");p.add_argument("--adaptive-inter",action="store_true");p.add_argument("--adaptive-partition",action="store_true");p.add_argument("--half-pel",action="store_true");p.add_argument("--qindex",type=int,choices=range(128,241,16),default=128);p.add_argument("--target-bps",type=int);p.add_argument("--rate-mode",choices=("feedback","bounded-search"),default="feedback");p.add_argument("--directional-intra",action="store_true");p.add_argument("--rd-zero",action="store_true");p.add_argument("--radius",type=int,choices=(16,32),default=16);p.add_argument("--gop",type=int,default=4);p.add_argument("--gpu",action="store_true");p.add_argument("--gpu-residual",action="store_true");p.add_argument("--gpu-adaptive",action="store_true")
    a=p.parse_args();geometry=tuple(map(int,a.geometry.split("x")))
    need(os.sched_getaffinity(0)=={0},"CPU0")
    need(not a.gpu_adaptive or (a.gpu and a.adaptive_partition and a.adaptive_inter and not a.gpu_residual),"adaptive GPU requires GPU and adaptive key/inter; excludes fixed batch")
    need(not a.gpu_residual or a.gpu,"GPU residual requires GPU")
    need(not a.partition_motion or a.adaptive_inter,"partition motion requires adaptive inter")
    need(not (a.tx_select or a.tx16) or a.adaptive_inter,"TX select requires adaptive inter")
    need(not a.adaptive_partition or not a.directional_intra,"adaptive key partition requires DC intra")
    need(not a.adaptive_inter or ((not a.gpu or a.gpu_adaptive) and (not a.half_pel or a.partition_motion)),"adaptive inter requires aligned adaptive backend")
    from deblock import config
    config(a.deblock_level,a.deblock_chroma,a.deblock_sharpness)
    if a.gpu:bounded_gpu();guard.gpu_snapshot()
    with tempfile.TemporaryDirectory(prefix="gpu-av1-stream-build-") as b:
        lib,motion,cubin=build(Path(b)/"build",a.gpu,a.gpu_residual or a.gpu_adaptive)
        internal=(1920,1088) if geometry==(1920,1080) else geometry
        native=NativeCPU(lib,internal,max_frames=PROFILES[geometry][3],qindex=a.qindex)
        print(json.dumps(stream(a.input,a.out_dir,geometry,a.gop,native,motion,cubin,a.gpu_residual,a.radius,a.rd_zero,a.directional_intra,a.target_bps,a.half_pel,a.adaptive_partition,a.adaptive_inter,a.deblock_level,a.deblock_chroma,a.deblock_sharpness,a.partition_motion,2 if a.tx16 else a.tx_select,"auto" if a.cdef_auto else a.cdef,("sgr",*a.sgr_full) if a.sgr_full is not None else ("sgr",*a.sgr) if a.sgr is not None else "switchable" if a.restoration_auto else "auto" if a.wiener_auto else a.wiener_yuv if a.wiener_yuv is not None else a.wiener_2d if a.wiener_2d is not None else a.wiener,a.intra_tx,a.gpu_adaptive,a.rate_mode)),flush=True)
    signal.setitimer(signal.ITIMER_REAL,0)
if __name__=="__main__":main()
