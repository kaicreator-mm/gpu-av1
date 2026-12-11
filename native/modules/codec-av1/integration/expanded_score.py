"""Distinct 32-slot SM70 numeric ABI for the expanded Q8 residual candidate."""
import struct
from pathlib import Path
from schedule_portfolio import need
from stream_output import digest_file
from contextlib import contextmanager

def scan_tables(spec,prefix=32):
    need(prefix in (32,64),'expanded score prefix')
    from extract_cdf_tables import SPEC_BLOBS,git_blob_sha1,parse_c_array
    raw=(Path(spec)/'10.additional.tables.md').read_bytes()
    need(git_blob_sha1(raw)==SPEC_BLOBS['10.additional.tables.md'],'expanded score spec pin')
    return {n:tuple(parse_c_array(raw.decode(),f'Default_Scan_{min(n,32)}x{min(n,32)}')[:prefix]) for n in (16,32,64)}

def kernel_source(inverse,score,spec,prefix=32):
    need(prefix in (32,64),'expanded kernel prefix')
    # Reuse the inherited exact transform and score group arithmetic; distinct
    # symbol and layout. Source composition is explicit and reproducible.
    raw=Path(score).read_text().split('// Preserve original compact ABI.')[0]
    for a,b in (('void score_group(', 'void expanded_group('),('h+2+16*ticket',f'h+2+{prefix}*ticket'),('in+8+64*count',f'in+8+{4*prefix}*count'),('k<16',f'k<{prefix}'),('sparse_scan[k]','expanded_scan[k]')):
        need(raw.count(a)==1,'expanded kernel source contract '+a);raw=raw.replace(a,b)
    s=scan_tables(spec,prefix)
    need(all(s[16][i]//16==s[32][i]//32 and s[16][i]%16==s[32][i]%32 for i in range(prefix)),'expanded coordinate parity')
    scan='__device__ __constant__ int expanded_scan['+str(prefix)+']={'+','.join(map(str,s[32]))+'};\n'
    entry="""extern "C" __global__ void expanded_score32(const unsigned char* in,unsigned char* out,unsigned count){
    unsigned t=blockIdx.x;if(t>=count)return;
    __shared__ int matrix[4096],errors[64],failure;
    int n=*reinterpret_cast<const int*>(in);
    expanded_group(in,out+t*(12+n*n),count,t,t,matrix,errors,&failure);
}
"""
    result=Path(inverse).read_text()+'\n'+scan+raw+entry
    return result if prefix==32 else result.replace('expanded_group','frequency64_group').replace('expanded_score32','frequency64_score')

class Score32:
    def __init__(self,d,scans):
        self.d=d;self.scans=scans;self.kernel=d.function('expanded_score32')
        self.in_cap=8+256+8192;self.out_cap=2*(12+4096)
        self.ps=d.reserve([self.in_cap,self.out_cap]);self.failed=False
        self.stats=dict(calls=0,candidates=0,expanded_candidates=0,upload_bytes=0,download_bytes=0,by_size={n:0 for n in scans})
    def __call__(self,n,src,pred,vectors,ordinal):
        from driver import U
        need(not self.failed and n in self.scans and len(src)==len(pred)==n*n and type(ordinal) is int and ordinal>=0 and type(vectors) is list and 1<=len(vectors)<=2,'expanded score extent')
        try:
            scan=self.scans[n];vals=[]
            for v in vectors:
                need(type(v) is list and len(v)==min(n,32)**2 and all(type(x) is int for x in v),'expanded score coeff type')
                q=[v[p] for p in scan]
                need(abs(q[0])<=1023 and all(abs(x)<=255 for x in q[1:]) and any(q[1:]) and v.count(0)+sum(x!=0 for x in q)==len(v),'expanded score coefficient bound')
                vals.extend(q);self.stats['expanded_candidates']+=int(any(q[16:]) or any(abs(x)>63 for x in q[1:]))
            count=len(vectors);raw=struct.pack('<'+'i'*(2+32*count),n,8,*vals)+bytes(src)+bytes(pred)
            stride=12+n*n;length=count*stride;d=self.d
            need(len(raw)<=self.in_cap and length<=self.out_cap,'expanded score capacity')
            d.guard_scratch(d.scratch_bound(self.kernel,count,64),self.in_cap+self.out_cap)
            d.upload(self.ps[0],raw);d.memset(self.ps[1],255,length)
            d.invoke(self.kernel,count,64,[*self.ps,U(count)],None);d.sync()
            data=d.download(self.ps[1],length);out=[]
            for i in range(count):
                o=i*stride;ticket,e,sse=struct.unpack_from('<iii',data,o)
                need(ticket==i and e>=0,'expanded score ticket/status')
                if e:
                    axis,v=divmod(e-1,64*4096);vec,rem=divmod(v,4096);stage,op=divmod(rem-1,128);op,comp=divmod(op,2)
                    need(axis in (0,1) and 0<=vec<n and 2<=stage<=31 and sse==-1,'expanded score arithmetic failure')
                    out.append(dict(ordinal=ordinal,status='NONCONFORMING_ARITHMETIC',axis=('row','column')[axis],vector=vec,stage=stage,operation=op,component=comp))
                else:
                    need(0<=sse<=n*n*65025,'expanded score SSE')
                    out.append(dict(ordinal=ordinal,status='OK',recon=list(data[o+12:o+stride]),sse=sse))
            self.stats['calls']+=1;self.stats['candidates']+=count;self.stats['by_size'][n]+=count;self.stats['upload_bytes']+=len(raw);self.stats['download_bytes']+=length
            return out
        except BaseException:self.failed=True;raise
    def finish(self):
        need(not self.failed and self.stats['expanded_candidates']>0 and self.d.launches==self.stats['calls'],'expanded score completion')
        need(sum(self.stats['by_size'].values())==self.stats['candidates'],'expanded size accounting')
        return dict(self.stats,by_size=dict(self.stats['by_size']))

@contextmanager
def score_scope(cubin,spec):
    from driver import Device
    d=Device(Path(cubin).read_bytes())
    try:yield Score32(d,scan_tables(spec))
    finally:
        cleanup=d.close()
        need(d.context_destroyed and not cleanup,'expanded GPU cleanup')
