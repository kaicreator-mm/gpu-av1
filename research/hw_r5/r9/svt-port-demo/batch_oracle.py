from pathlib import Path
import ctypes as C, subprocess, random, hashlib, time, json
root=Path.cwd()
def extract(path,signature):
 s=path.read_text(); a=s.index(signature); b=s.index('{',a); depth=1; i=b+1
 while depth:
  depth+=(s[i]=='{')-(s[i]=='}');i+=1
 return s[a:i]
sad=extract(root/'source/Source/Lib/C_DEFAULT/compute_sad_c.c','void svt_sad_loop_kernel_c(')
eob=extract(root/'source/Source/Lib/Codec/full_loop.c','static INLINE void update_coeff_eob_fast(').replace('static INLINE void','void',1)
head='#include <stdint.h>\n#include <stdlib.h>\n#define EB_ABS_DIFF(a,b) abs((int)(a)-(int)(b))\n#define ROUND_POWER_OF_TWO(x,n) (((x)+(1<<((n)-1)))>>(n))\ntypedef int32_t TranLow;\n'
# Compile exact scalar bodies with their bounded integer macro definitions.
(root/'upstream_oracle.c').write_text(head+sad+'\n'+eob+'\n')
subprocess.run(['gcc','-O3','-shared','-fPIC','upstream_oracle.c','-o','upstream_oracle.so'],check=True)
lib=C.CDLL(str(root/'upstream_oracle.so'))
P=C.c_void_p; U=C.c_uint32; I=C.c_int16; S=C.c_uint64; B=C.c_uint8
args=[P,U,P,U,U,U,C.POINTER(S),C.POINTER(I),C.POINTER(I),U,B,I,I]
oracle=lib.svt_sad_loop_kernel_c;oracle.argtypes=args;oracle.restype=None
# Locally built exact ELF, resolve non-exported AVX2 symbol relative to exported ABI symbol.
# Research harness only: never use offsets in product code. Check CPU AVX2 first.
svt=root/'source/Bin/Release/libSvtAv1Enc.so.2.3.0'
symbols={}
for line in subprocess.check_output(['nm','-an',str(svt)],text=True).splitlines():
 p=line.split()
 if len(p)==3 and p[2] in ['svt_av1_enc_init_handle','svt_sad_loop_kernel_avx2_intrin']:symbols[p[2]]=int(p[0],16)
assert 'avx2' in Path('/proc/cpuinfo').read_text() and len(symbols)==2
dll=C.CDLL(str(svt));base=C.cast(dll.svt_av1_enc_init_handle,P).value-symbols['svt_av1_enc_init_handle']
avx=C.CFUNCTYPE(None,*args)(base+symbols['svt_sad_loop_kernel_avx2_intrin'])
rng=random.Random(90210)
def call(fn,src,ref,q):
 bw,bh,ss,rs,raw,sw,sh,skip=q
 sad=S();x=I(-7);y=I(-9)
 fn(src,ss,ref,rs,bh,bw,C.byref(sad),C.byref(x),C.byref(y),raw,skip,sw,sh)
 return sad.value,x.value,y.value
def emu(src,ref,q):
 bw,bh,ss,rs,raw,sw,sh,skip=q
 best=[(0xffffff,2**32-1)]*8
 for warp in range(8):
  for k in range(warp,sw*sh,8):
   y,x=divmod(k,sw)
   if bw==16 and bh<=16 and skip and y%2==0:continue
   cost=sum(abs(src[b*ss+a]-ref[y*raw+x+b*rs+a]) for b in range(bh) for a in range(bw))
   best[warp]=min(best[warp],(cost,k))
 cost,k=min(best)
 return (cost,-7,-9) if k==2**32-1 else (cost,k%sw,k//sw)
# Real image data, with deterministic shifted source regions and synthetic corners.
rawvideo=(root/'probe48.yuv').open('rb');frame=rawvideo.read(1920*1080);rawvideo.seek(1920*1080*3//2);frame2=rawvideo.read(1920*1080)
cases=[];avx_mismatch=[];evals=0;pix=0
for i in range(64):
 bw,bh=[(8,8),(16,8),(16,16),(32,16),(32,32),(64,32),(64,64),(4,4)][i%8]
 sw,sh=[(8,8),(13,7),(16,9),(24,12)][(i//8)%4]
 skip=int(i%5==0 and bw==16);ss=bw+32;raw=sw+bw+64;rs=raw*(2 if i%3==0 else 1)
 src=bytearray(ss*bh+64);ref=bytearray(raw*(sh+bh*2+4)+64)
 if i<32:
  ox=80+(i*47)%1400;oy=80+(i*13)%700
  for y in range(bh):src[y*ss:y*ss+bw]=frame[(oy+y)*1920+ox:(oy+y)*1920+ox+bw]
  for y in range(sh+bh*2+4):
   off=(oy-8+y)*1920+ox-8;ref[y*raw:y*raw+raw]=frame2[off:off+raw]
 elif i%7==0:src[:]=bytes([91])*len(src);ref[:]=bytes([91])*len(ref)
 else:
  src[:]=rng.randbytes(len(src));ref[:]=rng.randbytes(len(ref))
 q=(bw,bh,ss,rs,raw,sw,sh,skip)
 a=(B*len(src)).from_buffer(src);b=(B*len(ref)).from_buffer(ref)
 o=call(oracle,a,b,q);m=emu(src,ref,q);v=call(avx,a,b,q)
 assert o==m,(i,q,o,m)
 if v!=o:avx_mismatch.append(dict(i=i,q=q,scalar=o,avx=v))
 cases.append((a,b,q))
 n=sw*(sh//2 if skip else sh);evals+=n;pix+=n*bw*bh
print('ME_BATCH',len(cases),'candidates',evals,'pixel_absdiff',pix,'oracle_exact',len(cases),'avx_mismatch',avx_mismatch,flush=True)
for name,fn in [('scalar',oracle),('svt_avx2',avx)]:
 t=time.perf_counter()
 for repeat in range(10):
  for a,b,q in cases:call(fn,a,b,q)
 print('ME_HOST_TIMING',name,'calls',len(cases)*10,'ms',(time.perf_counter()-t)*1000,flush=True)
f=lib.update_coeff_eob_fast;f.argtypes=[C.POINTER(C.c_uint16),C.c_int,P,P,P,P,P];f.restype=None
coeffs=0;zero=0;changed=0
for i in range(2048):
 n=[16,64,256,1024][i%4];shift=i%3
 scan=list(range(n));rng.shuffle(scan);dq=[rng.randint(1,2048),rng.randint(1,2048)]
 coeff=[rng.randint(-4096,4096) for _ in range(n)]
 qc=[rng.randint(-4,4) for _ in range(n)];dqc=[x*(dq[int(j!=0)]>>shift) for j,x in enumerate(qc)]
 e=rng.randrange(n+1); 
 for j in scan[e:]:qc[j]=dqc[j]=0
 if i%8==0:coeff=[0]*n
 x=(C.c_int32*n)(*coeff);q=(C.c_int32*n)(*qc);d=(C.c_int32*n)(*dqc);s=(I*n)(*scan);v=(I*2)(*dq);end=C.c_uint16(e)
 f(C.byref(end),shift,v,s,x,q,d)
 last=max((j+1 for j in range(e) if qc[scan[j]] and (abs(coeff[scan[j]])<<(1+shift))>=dq[int(scan[j]!=0)]+((dq[int(scan[j]!=0)]*70+64)>>7)),default=0)
 for j in scan[last:e]:qc[j]=dqc[j]=0
 assert (last,qc,dqc)==(end.value,list(q),list(d)),i
 coeffs+=e;zero+=last==0;changed+=last!=e
print('EOB_BATCH',2048,'scan_positions',coeffs,'zero_eob',zero,'changed_eob',changed,'exact',2048,flush=True)
print('SVT_ELF_SHA256',hashlib.sha256(svt.read_bytes()).hexdigest())
print('ORACLE_SHA256',hashlib.sha256((root/'upstream_oracle.c').read_bytes()).hexdigest())
