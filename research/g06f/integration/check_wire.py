# Adaptation of independent #21/7386874127 parser for developer mixed-mode check.
# This adaptation is NOT a new independent Oracle.
import sys,struct,json,hashlib,subprocess,math
from pathlib import Path
from fractions import Fraction as F
D=Path(__file__).resolve().parent
C=json.loads((D.parent/'f01'/'cdf_tables.json').read_text())
SCAN=(0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5)
W,H=192,256
N=W*H*3//2
P=(20137,21547,23078,29566,29837,30261,30524,30892,31724,32768)
S=((31671,32768),(16515,32768),(4576,32768))
Y=(15588,17027,19338,20218,20682,21110,21825,23244,24189,28165,29093,30466,32768)
UV=(22631,24152,25378,25661,25986,26520,27055,27923,28244,30059,30941,31961,32768)
R=((4897,1555,4236,8650,904,1444),(16973,16751,19647,24773,11014,15087),(29744,30279,31194,31895,26875,30304))
NEW=(24035,16630,15339,8386,12222,4676)
def ck(v,m):
    if not v: raise AssertionError(m)
def sha(b):return hashlib.sha256(b).hexdigest()
class Bits:
    def __init__(self,b):self.b=b;self.pos=0
    def read(self,n):
        z=0
        for i in range(n):
            ck(self.pos<len(self.b)*8,'truncated bitstream')
            z=2*z+((self.b[self.pos//8]>>(7-self.pos%8))&1);self.pos+=1
        return z
    def expect(self,n,v):ck(self.read(n)==v,('header field',self.pos,n,v))
    def tail(self):
        self.expect(1,1)
        while self.pos<len(self.b)*8:self.expect(1,0)
class Ent:
    def __init__(self,b):
        self.bits=Bits(b);self.value=32767^self.bits.read(15);self.r=32768;self.count=0
    def read(self,cdf):
        # AV1 symbol decoder: normalized inverse CDF boundaries.
        r=self.r;v=self.value;n=len(cdf)
        upper=r
        for i,p in enumerate(cdf):
            lower=(((r>>8)*((32768-p)>>6))>>1)+4*(n-i-1)
            if v>=lower:break
            upper=lower
        width=upper-lower
        ck(width>0 and lower<=v<upper,'entropy interval')
        shift=16-width.bit_length()
        self.r=width<<shift
        self.value=((v-lower)<<shift)|((1<<shift)-1-self.bits.read(shift))
        ck(0<=self.value<self.r,'normalized interval')
        self.count+=1
        return i
    def bit(self):return self.read((16384,32768))
    def expect(self,cdf,v):ck(self.read(cdf)==v,('syntax symbol',self.count,v))
    def end(self):
        # arithmetic lookahead includes 15 bits; termination is one then zero padding
        self.bits.pos-=15;self.bits.tail()
def obu(p):
    i=0;out=[]
    while i<len(p):
        st=i;h=p[i];i+=1;ck(h&0x87==2,'OBU header')
        size=0
        for j in range(8):
            b=p[i];i+=1;size|=(b&127)<<(7*j)
            if b<128:break
        else:raise AssertionError('leb128')
        ck(i+size<=len(p),'OBU size');out.append((h>>3,p[i:i+size],i+size-st));i+=size
    return out
def seq(b,geometry=(192,256),cdef=False,restoration=False):
    large=geometry==(640,384);hd=geometry in ((1920,1088),(1920,1080));w,h=geometry;wb,hb=(11,11) if hd else (10,9) if large else (8,8)
    r=Bits(b)
    for n,v in [(3,0),(1,0),(1,0),(1,1),(32,1),(32,9000),(1,1)]:r.expect(n,v)
    z=0
    while r.read(1)==0:z+=1;ck(z<32,'uvlc')
    ck((1<<z)+r.read(z)-1==299,'fps')
    for n,v in [(1,0),(1,1),(5,0),(12,0),(5,8 if hd else int(large)),*([(1,0)] if hd else []),(1,1),(4,0),(4,wb-1),(4,hb-1),(wb,w-1),(hb,h-1)]:r.expect(n,v)
    for i in range(18):r.expect(1,int(bool(cdef)) if i==12 else int(bool(restoration)) if i==13 else 0)
    r.expect(2,0);r.expect(1,0);r.expect(1,0);r.tail()
def hdr(b,qindex=128,levels=(0,0,0,0,0),tx_select=False,cdef=None,return_cdef=False,restoration=None,intra_tx=False):
    r=Bits(b);r.expect(1,0);typ=r.read(2);ck(typ in (0,1),'frame type');r.expect(1,1)
    if typ:r.expect(1,1)
    r.expect(1,1);r.expect(1,0)
    if typ:
        r.expect(8,1)
        for i in range(7):r.expect(3,i)
    r.expect(1,0)
    if typ:
        for n,v in [(1,0),(1,0),(2,0),(1,0)]:r.expect(n,v)
    for n,v in [(1,1),(1,0),(1,0),(8,qindex),(1,0),(1,0),(1,0),(1,0),(1,0),(1,0),(6,levels[0]),(6,levels[1]),*([(6,levels[2]),(6,levels[3])] if levels[0] or levels[1] else []),(3,levels[4]),(1,0)]:r.expect(n,v)
    if cdef=="auto":
        from cdef import PORTFOLIO
        d=r.read(2)+3;r.expect(2,0)
        p=r.read(4);s=r.read(2);u=r.read(4);v=r.read(2)
        cdef=(d,p,4 if s==3 else s,u,4 if v==3 else v)
        ck(cdef in PORTFOLIO,"CDEF auto palette")
    elif cdef is not None:
        d,p,s,u,v=cdef
        for n,v in ((2,d-3),(2,0),(4,p),(2,3 if s==4 else s),(4,u),(2,3 if v==4 else v)):r.expect(n,v)
    if restoration is not None:
        from restoration_wire import is_yuv,is_sgr
        uv=2 if is_yuv(restoration) else 0
        for n,v in ((2,1 if restoration=="switchable" else 3 if is_sgr(restoration) else 2),(2,uv),(2,uv),(1,0)):r.expect(n,v)
        if uv:r.expect(1,1)
    r.expect(1,int(bool(tx_select if typ else intra_tx)))
    if typ:r.expect(1,0)
    r.expect(1,1)
    if typ:
        for i in range(7):r.expect(1,0)
    r.tail();return (typ,cdef) if return_cdef else typ
def cdf(name,*idx):
    x=C[name]
    for i in idx:x=x[str(i)]
    return x
def coeff(e,plane,a,l,visible_h4=None):
    pt=int(plane>0);tx=3 if pt else 4
    ctx=7+int(a[0]!=0)+int(l[0]!=0) if pt else 0
    q=[0]*1024
    if e.read(C['txb_skip']['uv_ctx'+str(ctx) if pt else 'y_ctx0']):return q,(0,0)
    p=e.read(cdf('eob_pt_1024',pt))+1
    ck(p<=5,'EOB point cap')
    if p<=2:n=p
    else:
        n=(1<<(p-2))+1
        n+=e.read(cdf('eob_extra',tx,pt,p-3))<<(p-3)
        for shift in range(p-4,-1,-1):n+=e.bit()<<shift
    ck(1<=n<=16,'EOB cap')
    for i in range(n-1,-1,-1):
        pos=SCAN[i];y,x=divmod(pos,32)
        if i==n-1:
            ctx=0 if i==0 else 1
            m=1+e.read(cdf('coeff_base_eob',tx,pt,ctx))
        else:
            total=sum(min(q[(y+dy)*32+x+dx],3) for dy,dx in ((0,1),(1,0),(1,1),(0,2),(2,0)) if y+dy<32 and x+dx<32)
            off=C['dct_dct_context']['coeff_base_ctx_offset_tx'+str(32 if pt else 64)][min(y,4)][min(x,4)]
            ctx=0 if pos==0 else min((total+1)//2,4)+off
            m=e.read(cdf('coeff_base',tx,pt,ctx))
        if m==3:
            total=sum(min(q[(y+dy)*32+x+dx],15) for dy,dx in ((0,1),(1,0),(1,1)) if y+dy<32 and x+dx<32)
            ctx=min((total+1)//2,6)+(0 if pos==0 else 7 if x<2 and y<2 else 14)
            for _ in range(4):
                k=e.read(cdf('coeff_br',pt,ctx));m+=k
                if k<3:break
        q[pos]=m
    cat=0;total=0
    for i in range(n):
        pos=SCAN[i];m=q[pos]
        if not m:continue
        if i==0:
            s=((a[1]==2)-(a[1]==1))*(16 if plane==0 else 8)+((l[1]==2)-(l[1]==1))*(visible_h4 if visible_h4 is not None else (16 if plane==0 else 8))
            neg=e.read(cdf('dc_sign',pt,0 if s==0 else 1 if s<0 else 2));cat=1 if neg else 2
        else:neg=e.bit()
        if m==15:
            k=0
            while e.bit()==0:k+=1;ck(k<=9,'Golomb cap')
            val=1
            for _ in range(k):val=2*val+e.bit()
            m=14+val
        ck(m<=(1023 if i==0 else 63),'coefficient cap');total+=m;q[pos]=-m if neg else m
    return q,(min(total,63),cat)
def parse_tile(b,typ,dc_only,ref,index,inverse,geometry=(192,256),motion=False,visible_height=None,radius=16,directional=False,qindex=128,half=False):
    if motion:
        import mv_contract as mv
        committed={};motion_rows=[]
    W,H=geometry;cols,rows=W//64,H//64;N=W*H*3//2
    e=Ent(b);above=[[(0,0)]*cols for _ in range(3)];askip=[0]*cols;out=bytearray(N);vec=[];stats={'mixed':0,'high_mixed':0,'max_dc':0,'max_ac':0,'eob':0,'nonzero':0}
    amode=[0]*cols;intra=[]
    if directional:
        import intra_modes as im
    for by in range(rows):
        left=[(0,0)]*3;lskip=0;lmode=0
        for bx in range(cols):
            e.expect(P,0);skip=e.read(S[askip[bx]+lskip]);askip[bx]=lskip=skip
            if typ:
                neighbors=int(bx>0)+int(by>0);rc=2 if neighbors else 1
                e.expect((806,32768),1)
                for i in (0,2,3):e.expect((R[rc][i],32768),0)
                if motion:
                    info=mv.stack(committed,bx,by,geometry,ordered_local=True,radius=radius,half=half)
                    if e.read((NEW[info["new_ctx"]],32768)):
                        e.expect((2175,32768),0);vector=(0,0);mode="GLOBALMV"
                    else:
                        mode="NEWMV"
                        if info["num"]>1:e.expect((mv.DRL[info["drl"][0]],32768),0)
                        joint=e.read(mv.JOINT);delta=[0,0]
                        for axis,mask in ((0,2),(1,1)):
                            if joint&mask:
                                neg=e.read((16384,32768));cls=e.read(mv.CLASS);ck(cls<=(5 if radius==32 else 4),"MV class")
                                if cls==0:
                                    d=e.read((216*128,32768));fr=e.read(mv.FR0[d]);ck(half or fr==3,"integer fraction");mag=d*8+fr*2+2
                                else:
                                    d=sum(e.read((mv.BIT[j],32768))<<j for j in range(cls))
                                    fr=e.read(mv.FR);ck(half or fr==3,"integer fraction");mag=(2<<(cls+2))+8*d+fr*2+2
                                delta[axis]=-mag if neg else mag
                        vector=tuple(a+b for a,b in zip(info["pred"],delta))
                        ck(vector!=(0,0) and mv.legal(vector,bx,by,W,H,radius,half),"NEWMV domain")
                    committed[bx,by]=(mode,vector)
                    motion_rows.append(dict(x=bx,y=by,mode=mode,mv=list(vector),pred_mv=list(info["pred"]),new_ctx=info["new_ctx"]))
                else:
                    vector=(0,0)
                    e.expect((NEW[(0,3,5)[neighbors]],32768),1);e.expect((2175,32768),0)
            else:
                if directional:
                    ym=e.read(im.Y[amode[bx]][lmode]);ck(ym in (0,1,2),"key mode")
                    if ym:
                        ck((ym==1 and by>0) or (ym==2 and bx>0),"key directional edge")
                        e.expect(im.ANGLE[ym-1],3)
                    e.expect(im.UV[ym],0);amode[bx]=lmode=ym
                    intra.append(ym)
                else:ym=0;e.expect(Y,0);e.expect(UV,0)
            for plane,n in enumerate((64,32,32)):
                vh=visible_height//(1 if plane==0 else 2) if visible_height is not None else None
                h4=min(n,vh-by*n)//4 if vh is not None else None
                q,c=([0]*1024,(0,0)) if skip else coeff(e,plane,above[plane][bx],left[plane],h4)
                above[plane][bx]=left[plane]=c
                ac=max(abs(z) for z in q[1:]);ck(not dc_only or ac==0,'DC-only stream AC')
                stats['max_dc']=max(stats['max_dc'],abs(q[0]));stats['max_ac']=max(stats['max_ac'],ac)
                stats['mixed']+=bool(q[0] and ac);stats['high_mixed']+=bool(abs(q[0])>63 and ac)
                stats['nonzero']+=bool(q[0]);stats['eob']=max(stats['eob'],max((i+1 for i,p in enumerate(SCAN) if q[p]),default=0))
                off=(0,W*H,W*H+W*H//4)[plane];w=W if plane==0 else W//2
                start=off+by*n*w+bx*n
                if typ:
                    scale=1 if plane==0 else 2
                    predstart=start+vector[0]//(8*scale)*w+vector[1]//(8*scale)
                    if half:
                        from subpel import scalar
                        pred=scalar(ref,geometry,plane,bx,by,vector,visible_height)
                    else:pred=[z for j in range(n) for z in ref[predstart+j*w:predstart+j*w+n]]
                else:
                    side=list(out[start-w:start-w+n]) if by else []
                    if bx:side.extend(out[start+min(j,vh-by*n-1)*w-1] if vh is not None else out[start+j*w-1] for j in range(n))
                    if directional and plane==0 and ym==1:pred=list(out[start-w:start-w+n])*n
                    elif directional and plane==0 and ym==2:pred=[out[start+min(j,vh-by*n-1)*w-1] if vh is not None else out[start+j*w-1] for j in range(n) for _ in range(n)]
                    else:pred=[(sum(side)+len(side)//2)//len(side) if side else 128]*(n*n)
                v=inverse(dict(size=n,qindex=qindex,ordinal=index*cols*rows*3+len(vec),coeff=q,prediction=pred))
                ck(v['status']=='OK','independent inverse status')
                for j in range(n):out[start+j*w:start+j*w+n]=bytes(v['recon'][j*n:(j+1)*n])
                vec.append(q)
    e.end();stats['symbols']=e.count
    if motion and typ:stats['motion']=motion_rows
    if directional and not typ:stats['intra_modes']=intra
    ck(e.count<=(510*(878 if typ and motion else 863) if geometry==(1920,1088) else (52680 if typ and motion else 51780) if geometry==(640,384) else 1020+48 if typ and dc_only else 10536 if typ and motion else 10356 if typ else 12000),'symbol cap')
    return bytes(out),vec,stats
def parse(v,mode,inverse,geometry=(192,256),max_frames=4,radius=16,directional=False,qindex=128,half=False,adaptive=False,adaptive_inter=False,deblock_level=0,deblock_chroma=0,deblock_sharpness=0,partition_motion=False,tx_select=False,cdef_params=None,restoration=None,intra_tx=False):
    ck(geometry in ((192,256),(640,384),(1920,1088),(1920,1080)),'geometry')
    ck(cdef_params is None or (adaptive and adaptive_inter and geometry!=(1920,1080)),"CDEF requires aligned adaptive key/inter")
    from restoration_wire import symbol_budget
    ck(not intra_tx or (adaptive and geometry!=(1920,1080)),"intra TX requires aligned adaptive key")
    ck(restoration is None or (adaptive and adaptive_inter and geometry!=(1920,1080)),"Wiener requires aligned adaptive key/inter")
    edge=geometry==(1920,1080);internal=(1920,1088) if edge else geometry
    large=geometry==(640,384);hd=geometry in ((1920,1088),(1920,1080));W,H=geometry
    if deblock_level or deblock_chroma or deblock_sharpness:
        import deblock
        levels=deblock.config(deblock_level,deblock_chroma,deblock_sharpness)
    else:levels=(0,0,0,0,0)
    ck(not (large or hd) or mode in ('inter-ac','motion'),'large profile mode')
    ck(max_frames in (4,8) and (max_frames==4 or large),'frame bound')
    decode_rate=77856768 if hd else 10454400 if large else 5529600
    T=F(W*H,decode_rate);bitrate=12000000 if hd else 3000000 if large else 1500000
    unc=W*H*15//8;groupcap=1600000 if hd else 100000*max_frames if large else 66840
    magic,ver,hs,fourcc,w,h,rate,scale,num,unused=struct.unpack_from('<4sHH4sHHIIII',v)
    ck((magic,ver,hs,fourcc,w,h,rate,scale,unused)==(b'DKIF',0,32,b'AV01',W,H,30,1,0),'IVF')
    ck(2<=num<=max_frames,'frame count')
    i=32;decoded=[];frames=[];slots=[None]*8;last=F(0);bits=0;peak=0;pool=0;gen=0
    for t in range(num):
        size,stamp=struct.unpack_from('<IQ',v,i);i+=12
        ck(stamp==t and size<=len(v)-i,'IVF packet')
        obs=obu(v[i:i+size]);i+=size
        ck([o[0] for o in obs]==([2,1,3,4] if t==0 else [2,3,4]),'OBU ordering')
        ck(obs[0][1]==b'','temporal delimiter')
        if t==0:seq(obs[1][1],geometry,cdef_params is not None,restoration is not None)
        typ,selected_cdef=hdr(obs[-2][1],qindex,levels,tx_select,cdef_params,True,restoration,intra_tx);ck(t or typ==0,'first key');ck(mode!='f01' or typ==0,'F01 all key')
        if typ:ck(all(s is not None for s in slots[:7]) and slots[0]==t-1,'reference slot')
        ref=decoded[slots[0]] if typ else None
        if (adaptive and not typ) or (adaptive_inter and typ):
            ck(not edge and (typ or not directional),"aligned adaptive partition")
            from adaptive_partition import parse_key
            rec,vec,stats=parse_key(obs[-1][1],t,inverse,internal,qindex,ref,partition_motion and bool(typ),radius,half and bool(typ),tx_select if typ else False,restoration,intra_tx and not typ)
        else:
            rec,vec,stats=parse_tile(obs[-1][1],typ,mode not in ('f01','mixed','inter-ac','motion') or (mode=='mixed' and typ==1),ref,t,inverse,internal,motion=mode=='motion',visible_height=1080 if edge else None,radius=radius,directional=directional,qindex=qindex,half=half)
        if (adaptive and not typ) or (adaptive_inter and typ):
            ck(len(obs[-1][1])<=(15+13*(W//64)*(H//64)*((3605 if typ and partition_motion else 3477 if typ else 3457)+(3500 if tx_select==2 and typ else 5*int(bool(tx_select and typ)))+symbol_budget(restoration)+4*int(intra_tx and not typ))+7)//8,"partition tile bytes")
        else:
            ck(len(obs[-1][1])<=((15+13*510*(878 if typ and mode=='motion' else 863)+7)//8 if hd else (85607 if typ and mode=='motion' else 84145) if large else 2048 if typ and mode not in ('inter-ac','motion') else 65536),'tile bytes')
        # Annex A: 49152 luma, display rate 1474560; resource availability decode rate 5529600.
        related=sum(o[2] for o in obs if o[0] in (3,4,5,6));compressed=related-128
        ck(compressed>0 and F(unc,compressed)>=(F(22,5) if hd else F(5,2)),'compression ratio')
        # Annex E: first removal 70000/90000, decode time 80/9000, display interval 1/30.
        removal=F(70000,90000)+t*T;decode_end=removal+T;presentation=F(70000,90000)+T+t*F(1,30)
        arrival=max(last,removal-1)+F(size*8,bitrate);last=arrival;bits+=size*8;peak=bits
        ck(arrival<=removal and decode_end<=presentation,'Annex E arrival/decode')
        ck(size*8*30<=bitrate,'project peak frame rate')
        # no reuse needed for <=4 frames; count union of ref frames and unpresented player frames + current allocation.
        active=set(s for s in slots if s is not None)
        for f in frames:
            if F(f['presentation'])>=removal:active.add(f['index'])
        pool=max(pool,len(active)+1);ck(pool<=(4 if large and max_frames==4 else 10),'buffer pool')
        if typ:slots[0]=t
        else:gen+=1;slots=[t]*8
        if deblock_level and not edge:
            rec=deblock.apply(rec,internal,stats.get("partitions"),deblock_level,deblock_chroma,deblock_sharpness,stats.get("tx_splits"),stats.get("tx_grid"))
        pre_cdef=rec if restoration is not None else None
        if cdef_params is not None:
            import cdef
            rec=cdef.apply(rec,geometry,stats["skip_grid"],selected_cdef)
            stats["cdef_params"]=selected_cdef
        if restoration is not None:
            import restoration as lr
            rec=lr.apply_units(rec,geometry,stats["restoration_units"],pre_cdef,restoration) if restoration in ("auto","switchable") else lr.apply(rec,geometry,restoration,pre_cdef)
        if edge:
            planes=[];off=0
            for scale in (1,2,2):
                pw,ph=W//scale,H//scale;plane=rec[off:off+pw*ph];off+=pw*(1088//scale)
                planes.append(plane)
            shown=b"".join(planes)
            if deblock_level:shown=deblock.apply(shown,geometry,None,deblock_level,deblock_chroma,deblock_sharpness)
            planes=[];off=0
            for scale in (1,2,2):
                pw,ph=W//scale,H//scale;plane=shown[off:off+pw*ph];off+=pw*ph
                planes.append(plane+plane[-pw:]*(8//scale))
            rec=b"".join(planes)
        decoded.append(rec);frames.append(dict(index=t,type=typ,slots=slots[:],generation=gen,reference_sha256=sha(ref) if typ else None,recon_sha256=sha(rec),stats=stats,packet_bytes=size,ratio=float(F(unc,compressed)),arrival=str(arrival),removal=str(removal),presentation=str(presentation),coeffs=vec))
    ck(i==len(v) and peak<=groupcap and peak<=bitrate,'group/CPB')
    if edge:
        shown=[]
        for rec in decoded:
            off=0
            for scale in (1,2,2):
                pw=W//scale;shown.append(rec[off:off+pw*(H//scale)]);off+=pw*(1088//scale)
        pixels=b''.join(shown)
    else:pixels=b''.join(decoded)
    return pixels,frames,dict(peak_buffer_bits=peak,peak_pool=pool,max_decode_rate=decode_rate,display_rate=W*H*30)

