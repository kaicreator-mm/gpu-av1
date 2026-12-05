// Concatenated after accepted E01 inverse.cu and H01 search.cu.
// Each lane is one SB/mode/plane; candidates anchor, short, full.
// Fixed record: status, SSE, 16 signed coefficients, 4096 byte pixels.
constexpr int RS=4172; // trailing int: exact zero-residual SSE (anchor record)
__device__ int* record(unsigned char* out,int lane,int c){
 return reinterpret_cast<int*>(out+(lane*3+c)*RS);
}
__device__ long long rr(long long a,long long b){return a>=0?(a+b/2)/b:-((-a+b/2)/b);}
__device__ long long sum128(long long v,long long* scratch){
 int t=threadIdx.x;scratch[t]=v;__syncthreads();
 for(int k=64;k;k>>=1){if(t<k)scratch[t]+=scratch[t+k];__syncthreads();}
 long long z=scratch[0];__syncthreads();return z;
}
__device__ void coords(int lane,int first,int w,int h,const long long* motion,
 int &n,int &stride,int &origin,int &delta,int &plane){
 int sb=first+lane/6,mode=(lane/3)%2;plane=lane%3;
 n=plane?32:64;stride=plane?w/2:w;int s=plane?2:1;
 int off=plane?w*h+(plane-1)*w*h/4:0;
 origin=off+(sb/(w/64)*n)*stride+sb%(w/64)*n;
 delta=mode?(int(motion[sb*6+3])/s)*stride+int(motion[sb*6+2])/s:0;
}
extern "C" __global__ void propose(const unsigned char* src,const unsigned char* ref,
 const long long* motion,const int* tables,const int* basis,const long long* norms,
 unsigned char* out,int w,int h,int first,const unsigned char* prediction){
 int lane=blockIdx.x,t=threadIdx.x,n,stride,origin,delta,p;
 coords(lane,first,w,h,motion,n,stride,origin,delta,p);
 int count=n*n;const int* table=tables+(p?4095:0);int length=table[0];const int* levels=table+1;
 const int* b=basis+(p?15*4096:0);const long long* norm=norms+(p?15:0);
 int* a=record(out,lane,0),*sh=record(out,lane,1),*fu=record(out,lane,2);
 unsigned char* pixels=reinterpret_cast<unsigned char*>(a+18);
 __shared__ long long tmp[128];
 __shared__ int residual[4096],bestq,bestr,besterr,j,qs[16];
 long long diff=0;
 for(int i=t;i<count;i+=128){int o=origin+i/n*stride+i%n;diff+=int(src[o])-int(prediction?prediction[lane*4096+i]:ref[o+delta]);}
 long long total=sum128(diff,tmp);
 if(t==0){
  int lo=0,hi=length;
  while(lo<hi){int mid=(lo+hi)/2;if(static_cast<long long>(levels[2*mid])*count<total)lo=mid+1;else hi=mid;}
  j=lo;besterr=2147483647;bestq=0;bestr=0;
 }
 __syncthreads();
 for(int k=0;k<6;++k){
  int idx=max(0,j-2)+k;
  bool use=k==5||idx<min(length,j+3);
  int r=k==5||!use?0:levels[2*idx],q=k==5||!use?0:levels[2*idx+1];
  long long e=0;
  for(int i=t;i<count;i+=128){int o=origin+i/n*stride+i%n;int d=int(src[o])-pixel(prediction?prediction[lane*4096+i]:ref[o+delta],r);e+=d*d;}
  int v=int(sum128(e,tmp));
  if(t==0&&k==5)a[1042]=v; // reuse existing explicit zero DC candidate
  if(t==0&&use&&(v<besterr||(v==besterr&&(mag(q)<mag(bestq)||(mag(q)==mag(bestq)&&(q<bestq||(q==bestq&&r<bestr))))))){
    besterr=v;bestq=q;bestr=r;
  }
  __syncthreads();
 }
 for(int i=t;i<count;i+=128){int o=origin+i/n*stride+i%n;int v=pixel(prediction?prediction[lane*4096+i]:ref[o+delta],bestr);pixels[i]=v;residual[i]=int(src[o])-v;}
 if(t==0){a[0]=0;a[1]=besterr;a[2]=bestq;qs[0]=bestq;for(int k=1;k<16;++k)a[2+k]=0;}
 __syncthreads();
 for(int k=0;k<15;++k){
  long long dot=0;for(int i=t;i<count;i+=128)dot+=static_cast<long long>(residual[i])*b[k*count+i];
  long long val=sum128(dot,tmp);
  if(t==0){long long q=rr(32*val,norm[k]);qs[k+1]=int(q<-63?-63:q>63?63:q);}
  __syncthreads();
  int q=qs[k+1];if(q)for(int i=t;i<count;i+=128)residual[i]-=int(rr(static_cast<long long>(q)*b[k*count+i],32));
  __syncthreads();
 }
 if(t==0){
  bool short_ac=false,full_ac=false,different=false;
  for(int k=0;k<16;++k){int s=k<5?qs[k]:0;sh[k+2]=s;fu[k+2]=qs[k];
   if(k){short_ac|=s!=0;full_ac|=qs[k]!=0;different|=s!=qs[k];}}
  sh[0]=short_ac?0:-1;fu[0]=full_ac&&different?0:-1;sh[1]=fu[1]=-1;
 }
}
__device__ __constant__ int sparse_scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
extern "C" __global__ void reconstruct(const unsigned char* src,const unsigned char* ref,
 const long long* motion,unsigned char* out,int w,int h,int first,int qi,const unsigned char* prediction){
 int lane=blockIdx.x/2,c=blockIdx.x%2+1,t=threadIdx.x;
 int* a=record(out,lane,c);if(a[0]==-1)return;
 int n,stride,origin,delta,p;coords(lane,first,w,h,motion,n,stride,origin,delta,p);
 __shared__ int matrix[4096],err[64],failure;
 int v[64];
 if(t==0)failure=0;
 if(t<n){
  for(int j=0;j<n;++j)v[j]=0;
  if(t<32)for(int k=0;k<16;++k){int pos=sparse_scan[k];if(pos/32==t)v[pos%32]=dq(a[2+k],qi,n,pos);}
  int e=transform(v,lg(n));err[t]=e?1+t*4096+e:0;
  for(int j=0;j<n;++j)matrix[t*n+j]=clamp16(round2(v[j],rowshift(n)));
 }
 __syncthreads();if(t==0){for(int i=0;i<n;++i)if(err[i]){failure=err[i];break;}a[0]=failure;}
 __syncthreads();if(failure)return;
 int s=0;
 if(t<n){
  for(int i=0;i<n;++i)v[i]=matrix[i*n+t];
  int e=transform(v,lg(n));err[t]=e?1+64*4096+t*4096+e:0;
  unsigned char* pixels=reinterpret_cast<unsigned char*>(a+18);
  for(int i=0;i<n;++i){int o=origin+i*stride+t,r=round2(v[i],4);int z=pixel(prediction?prediction[lane*4096+i*n+t]:ref[o+delta],r);
   pixels[i*n+t]=z;int d=int(src[o])-z;s+=d*d;}
 }
 __syncthreads();if(t==0){for(int i=0;i<n;++i)if(err[i]){failure=err[i];break;}a[0]=failure;}
 __syncthreads();err[t]=s;__syncthreads();
 for(int k=32;k;k>>=1){if(t<k)err[t]+=err[t+k];__syncthreads();}
 if(t==0)a[1]=failure?-1:err[0];
}
