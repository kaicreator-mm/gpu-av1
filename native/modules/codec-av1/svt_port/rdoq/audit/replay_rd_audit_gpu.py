"""Bounded diagnostic CUDA replay; no production scheduler or speed claim."""
import ctypes as C
import fcntl
import os
from pathlib import Path
import stat
import struct
import sys

def need(ok, msg):
    if not ok:
        raise RuntimeError(msg)

def held(name, path):
    fd = int(os.environ[name])
    a,b = os.fstat(fd), os.stat(path)
    need(stat.S_ISREG(a.st_mode) and (a.st_dev,a.st_ino)==(b.st_dev,b.st_ino), 'lease identity')
    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
    with open(path,'rb') as f:
        try: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: pass
        else: raise RuntimeError('lease not held')

def capture(path):
    p=Path(path)
    need(p.stat().st_size<=16*1024*1024,'capture size')
    data=p.read_bytes(); pos=0
    def get(n):
        nonlocal pos
        need(pos+n<=len(data),'truncated')
        x=data[pos:pos+n]; pos+=n; return x
    jobs=bytearray(); arrays=[bytearray() for _ in range(8)]; expected=[bytearray() for _ in range(5)]
    total=0; count=0
    while pos<len(data):
        need(count<255,'count limit')
        get(8); h=struct.unpack('<27I',get(108)); n=h[2]
        need(h[0]==0x54583931 and h[1]==2 and 0<n<=1024 and 0<h[3]<=n and h[24:26]==(3880,88),'header')
        need(h[5]<19 and h[6]<16 and h[7]<2 and h[8]<2 and h[14]<13 and h[15]<3 and h[19]<2 and h[26]<=2,'context')
        # Original captures are trusted diagnostic inputs; reject invalid scan/extent.
        c,q,d,scan,dq,iq,rate,ec=(get(x) for x in (4*n,4*n,4*n,2*n,4,n,3880,88))
        need(sorted(struct.unpack('<%dh'%n,scan))==list(range(n)),'scan')
        need(min(struct.unpack('<2h',dq))>0,'dequant')
        txb=(n,h[3],*h[5:20],h[26])
        need(len(txb)==18,'Txb ABI')
        jobs.extend(struct.pack('<24I',*txb,total,total,total,count,count,2*count))
        for arr,x in zip(arrays,(c,q,d,scan,dq,iq,rate,ec)): arr.extend(x)
        qe,de,audit,cul=(get(x) for x in (4*n,4*n,24,1))
        for arr,x in zip(expected,(qe,de,struct.pack('<H',h[4]),audit,cul)): arr.extend(x)
        total+=n;count+=1
    need(count==255,'panel coverage')
    return jobs,arrays,expected,total

def run(paths,ptx):
    held('R9_ME_SHARED_FD','/home/cc/.cache/v100-shared-lease/lease.lock')
    held('R9_ME_PROJECT_FD','/home/cc/build/gpu-av1-physical.lock')
    panels=[capture(p) for p in paths]
    lib=C.CDLL('libcuda.so.1')
    need(not hasattr(lib,'r9_fake_live'),'real driver only')
    V=C.c_void_p; U=C.c_uint; D=C.c_uint64; Z=C.c_size_t; I=C.c_int
    def fn(name,*types):
        f=getattr(lib,name);f.argtypes=types;f.restype=I
        def call(*a):
            rc=f(*a);need(rc==0,f'{name}: {rc}')
        return call
    init=fn('cuInit',U);devget=fn('cuDeviceGet',C.POINTER(I),I)
    create=fn('cuCtxCreate_v2',C.POINTER(V),U,I);destroy=fn('cuCtxDestroy_v2',V)
    load=fn('cuModuleLoadData',C.POINTER(V),V);unload=fn('cuModuleUnload',V)
    function=fn('cuModuleGetFunction',C.POINTER(V),V,C.c_char_p)
    alloc=fn('cuMemAlloc_v2',C.POINTER(D),Z);free=fn('cuMemFree_v2',D)
    h2d=fn('cuMemcpyHtoD_v2',D,V,Z);d2h=fn('cuMemcpyDtoH_v2',V,D,Z)
    launch=fn('cuLaunchKernel',V,U,U,U,U,U,U,U,V,C.POINTER(V),V)
    sync=fn('cuCtxSynchronize')
    init(0);dev=I();devget(C.byref(dev),0);ctx=V();create(C.byref(ctx),0,dev)
    mod=V();total=0
    try:
        image=C.create_string_buffer(Path(ptx).read_bytes());load(C.byref(mod),image)
        kernel=V();function(C.byref(kernel),mod,b'r9_rdoq_audit_batch')
        for idx,(jobs,arrays,expected,n) in enumerate(panels):
            payload=[jobs,*arrays,bytes(510),bytes(255*24),bytes(255)]
            need(sum(map(len,payload))<16*1024*1024,'device bound')
            ptrs=[]
            try:
                for x in payload:
                    p=D();alloc(C.byref(p),len(x));ptrs.append(p)
                    buf=C.create_string_buffer(bytes(x));h2d(p,buf,len(x))
                args=[ptrs[0],U(255),*ptrs[1:]]
                ap=(V*len(args))(*(C.cast(C.byref(x),V) for x in args))
                launch(kernel,2,1,1,128,1,1,0,None,ap,None);sync()
                for j,(p,ref) in enumerate(zip([ptrs[2],ptrs[3],*ptrs[-3:]],expected)):
                    buf=C.create_string_buffer(len(ref));d2h(buf,p,len(ref))
                    need(buf.raw==ref,f'panel {idx} output {j} mismatch')
                print(f'GPU_RD_AUDIT panel={idx+1} exact=255 coeffs={n} q_dq_eob_rd_cul=exact',flush=True)
                total+=255
            finally:
                for p in reversed(ptrs):free(p)
    finally:
        try:
            if mod:unload(mod)
        finally:destroy(ctx)
    need(total==510,'coverage')
    print('GPU_RD_AUDIT_EXACT 510/510 terminal=0',flush=True)

if __name__=='__main__':
    need(len(sys.argv)==4,'usage: bbb-txb misty-txb audit.ptx or --preflight')
    if sys.argv[3]=='--preflight':
        for p in sys.argv[1:3]:
            jobs,arrays,expected,n=capture(p)
            print('GPU_RD_AUDIT_PREFLIGHT',len(jobs)//96,n)
    else:run(sys.argv[1:3],sys.argv[3])
