"""E02 admitted DC-only arbitrary-pixel video. No reference encoder."""
import sys,struct,json,base64,hashlib
from fractions import Fraction
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'g06d'))
import wire as prior
W,H,FRAME=prior.W,prior.H,prior.FRAME
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def sha(x):return hashlib.sha256(x).hexdigest()
def round2(x,s):return (x+(1<<(s-1)))//(1<<s) if s else x
def clip(x,lo,hi):return max(lo,min(hi,x))
def dc(q,n,qindex=128):
    from inverse_scalar import DC
    need(type(qindex) is int and 1<=qindex<=255,"DC qindex")
    d=clip((-1 if q<0 else 1)*((abs(q*DC[qindex])&0xffffff)//(4 if n==64 else 2 if n==32 else 1)),-32768,32767)
    return round2(round2(round2(round2(d*2896,12),2)*2896,12),4)
LEVELS={n:[(q,dc(q,n)) for q in range(-1023,1024)] for n in (32,64)}
def block(src,dst,w,x,y,n):
    sides=[]
    if y:sides.extend(dst[(y-1)*w+x:(y-1)*w+x+n])
    if x:sides.extend(dst[(y+j)*w+x-1] for j in range(n))
    p=(sum(sides)+len(sides)//2)//len(sides) if sides else 128
    samples=[v for j in range(n) for v in src[(y+j)*w+x:(y+j)*w+x+n]]
    S=sum(samples);SS=sum(v*v for v in samples);N=n*n
    best=None
    for q,r in LEVELS[n]:
        c=clip(p+r,0,255);sse=SS-2*c*S+N*c*c
        key=(sse,abs(q),q)
        if best is None or key<best[0]:best=(key,q,r,c)
    key,q,r,c=best
    for j in range(n):dst[(y+j)*w+x:(y+j)*w+x+n]=bytes([c])*n
    return dict(q=q,prediction=p,residual=r,reconstructed=c,sse=key[0],trials=2047,sum=S,squares=SS)
PART,SKIP,Y,UV=prior.PART,prior.SKIP,prior.Y,prior.UV
AZ=(31539,4656,16074,24704)
EOB=((6698,8334,11961,15762,20186,23862,27434,29326,31082,32050,32768),(20569,22426,25569,26859,28053,28913,29486,29724,29807,32570,32768))
BASE=((12358,24977,32768),(28482,31505,32768))
BR=((12162,18785,22648,32768),(13981,20067,23226,32768))
SIGN=((16000,13056,18816),(15232,12928,17280))
def symbol_rows(qs):
    need(len(qs)==12 and all(len(q)==3 and all(type(v) is int and -1023<=v<=1023 for v in q) for q in qs),'q domain')
    # One transform per plane and SB; full identical context entries compressed into one per neighbor.
    above=[[0]*3 for _ in range(3)];askip=[0]*3
    rows=[]
    for y in range(4):
        left=[0]*3;lskip=0
        for x in range(3):
            qv=qs[y*3+x];skip=int(not any(qv));sc=askip[x]+lskip
            def add(field,s,cdf,plane=-1,ctx=0):
                rows.append((dict(x=x,y=y,plane=plane,field=field,symbol=s,context=ctx),cdf))
            add('partition',0,PART);add('skip',skip,SKIP[sc],ctx=sc);add('y_mode',0,Y);add('uv_mode',0,UV)
            askip[x]=lskip=skip
            if not skip:
                for i,q in enumerate(qv):
                    pt=int(i!=0);a=above[i][x];l=left[i]
                    ctx=0 if not pt else 7+int(a!=0)+int(l!=0)
                    add('all_zero',int(q==0),(AZ[0 if not pt else ctx-6],32768),i,ctx)
                    if q:
                        m=abs(q);add('eob_pt_1024',0,EOB[pt],i)
                        add('coeff_base_eob',min(m,3)-1,BASE[pt],i)
                        if m>=3:
                            rem=m-3
                            for _ in range(4):
                                z=min(rem,3);add('coeff_br',z,BR[pt],i);rem-=z
                                if z<3:break
                        signsum=(a>0)-(a<0)+(l>0)-(l<0)
                        sc=1 if signsum<0 else 2 if signsum>0 else 0
                        add('dc_sign',int(q<0),(SIGN[pt][sc],32768),i,sc)
                        if m>=15:
                            bits=bin(m-14)[2:]
                            for bit in '0'*(len(bits)-1)+bits:add('golomb_bit',int(bit),(16384,32768),i)
            for i,q in enumerate(qv):above[i][x]=left[i]=q
    need(len(rows)<=1020,'symbol cap')
    return rows
def entropy(qs):
    rows=symbol_rows(qs);lo,R,L=0,32768,15
    for row,cdf in rows:
        s=row['symbol'];a=prior.cutoff(R,cdf,s);w=prior.cutoff(R,cdf,s-1)-a
        need(w>0,'interval')
        k=16-w.bit_length();lo=(lo+a)<<k;R=w<<k;L+=k
        row.update(renorm=k,range=R,loaded_bits=L)
    p=lo+(16383-lo)%32768;need(p<lo+R and p<1<<L,'representative')
    raw=((1<<L)-1)^p;data=(raw<<((-L)%8)).to_bytes((L+7)//8,'big')
    need(2<=len(data)<=1915,'tile cap')
    stream=int.from_bytes(data,'big');total=len(data)*8;pos=15;R=32768;v=32767^(stream>>(total-15))
    for row,cdf in rows:
        s=next(i for i in range(len(cdf)) if v>=prior.cutoff(R,cdf,i));need(s==row['symbol'],'replay symbol')
        lower=prior.cutoff(R,cdf,s);R=prior.cutoff(R,cdf,s-1)-lower;v-=lower;k=16-R.bit_length()
        R<<=k;need(pos+k<=total,'read bounds')
        new=(stream>>(total-pos-k))&((1<<k)-1);pos+=k;v=new^(((v+1)<<k)-1)
        need(0<=v<R and R==row['range'] and pos==row['loaded_bits'],'replay interval')
        row['replay_value']=v
    end=pos-15;need(stream&((1<<(total-end))-1)==1<<(total-end-1),'termination')
    return prior.obu(4,data),dict(symbols=[r for r,_ in rows],payload_bytes=len(data),loaded_bits=pos,final_range=R,symbol_max_bits=total-pos,trailing_bit_position=end)
def encode_frame(raw):
    src=[raw[:W*H],raw[W*H:W*H*5//4],raw[W*H*5//4:]];out=[bytearray(len(s)) for s in src];qs=[];blocks=[]
    for y in range(4):
        for x in range(3):
            rec=[block(src[i],out[i],W if i==0 else W//2,x*(64 if i==0 else 32),y*(64 if i==0 else 32),64 if i==0 else 32) for i in range(3)]
            qs.append([v['q'] for v in rec]);blocks.append(dict(x=x,y=y,planes=rec))
    t,l=entropy(qs);recon=b''.join(out)
    return t,recon,dict(blocks=blocks,tile=l,sse=sum(v['sse'] for b in blocks for v in b['planes']))
def timing(packets,related):
    Q=Fraction;peak=sum(len(p)*8 for p in packets);full=peak;total=0;rows=[]
    need(peak<=66840,'buffer bound')
    for i,(p,rel) in enumerate(zip(packets,related)):
        c=rel-128;need(c>0 and Q(92160,c)>=Q(5,2),'ratio')
        total+=len(p)*8;arrival=Q(total,1500000);rem=Q(7000+80*i,9000);end=rem+Q(80,9000);show=Q(7080+300*i,9000)
        need(arrival<=rem and rem<1 and end<=show,'timing')
        full-=len(p)*8
        rows.append(dict(index=i,related_bytes=rel,compressed_size=c,uncompressed_size=92160,compression_ratio=str(Q(92160,c)),dfg_bytes=len(p),cumulative_bits=total,last_arrival=str(arrival),removal=str(rem),decode_end=str(end),presentation=str(show),fullness_after=full,decoder_refs=[i]*8,player_buffers=list(range(i+1))))
    need(full==0,'buffer drain')
    return dict(level='2.0',peak_buffer_bits=peak,buffer_capacity_bits=1500000,display_rate=1474560,decode_rate=5529600,frames=rows)
def encode(raw):
    if type(raw) is not bytes or len(raw)%FRAME or not 2<=len(raw)//FRAME<=4:raise prior.InvalidInput('unsupported input length')
    n=len(raw)//FRAME;s,sl=prior.seq();h,hl=prior.header();packets=[];recon=[];frames=[];related=[]
    for i in range(n):
        t,y,l=encode_frame(raw[i*FRAME:(i+1)*FRAME])
        packets.append(prior.obu(2,b'')+(s if i==0 else b'')+h+t);related.append(len(h)+len(t));recon.append(y);frames.append(l)
    level=timing(packets,related)
    ivf=struct.pack('<4sHH4sHHIIII',b'DKIF',0,32,b'AV01',W,H,30,1,n,0)
    for i,p in enumerate(packets):ivf+=struct.pack('<IQ',len(p),i)+p
    y=b''.join(recon)
    return ivf,y,dict(sequence=sl,frame=hl,frames=frames,level=level,input_sha256=sha(raw),ivf_sha256=sha(ivf),recon_sha256=sha(y))
def main():
    try:
        v,y,l=encode(sys.stdin.buffer.read(FRAME*4+1))
        out=json.dumps(dict(admission='ACCEPTED',ivf=base64.b64encode(v).decode(),recon=base64.b64encode(y).decode(),ledger=l),separators=(',',':'),allow_nan=False)
        need(len(out)<=16*1024*1024,'output cap')
    except prior.InvalidInput as e:print(json.dumps(dict(admission='INVALID_REQUEST',reason=str(e))),file=sys.stderr);return 2
    except Exception as e:print(json.dumps(dict(process_failure=str(e),primary_type=type(e).__name__)),file=sys.stderr);return 1
    print(out);return 0
if __name__=='__main__':raise SystemExit(main())
