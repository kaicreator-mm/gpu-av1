// E03 native bounded logical-context asynchronous resident experiment, not a codec.
// Uses unchanged C01 gather_cta CUBIN, official CUDA 12.4 Driver API header.
#include <cuda.h>
#include <algorithm>
#include <array>
#include <chrono>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <fstream>
#include <iostream>
#include <numeric>
#include <stdexcept>
#include <string>
#include <tuple>
#include <thread>
#include <typeinfo>
#include <vector>
using Clock=std::chrono::steady_clock;using U=std::uint64_t;using D=std::array<int,16>;
constexpr int W=1920,H=1080,P=1952,PL=P*H,MAX=128*1024*1024;
static int seed=0;
static_assert(sizeof(D)==64&&sizeof(U)==8);
static double ms(Clock::time_point t){return std::chrono::duration<double,std::milli>(Clock::now()-t).count();}
static void require(bool x,const char*m){if(!x)throw std::runtime_error(m);}
static void ok(CUresult x,const char*n){if(x!=CUDA_SUCCESS)throw std::runtime_error(std::string(n)+":"+std::to_string(int(x)));}
#define CU(x) ok((x),#x)
int clamp(int a,int n){return std::max(0,std::min(n-1,a));}
int pixel(int ctx,int plane,int x,int y){return ((ctx%2?y:x)*13+ctx*29+plane*73+seed*(plane+1))&255;}
D make_desc(int c,int b,int j,int n,int ord){
 int req=j/128,k=j%128;
 int x=(req*47+b*137+c*19+seed*3)%(W-n+1),y=(req*61+b*89+c*23+seed*5)%(H-n+1);
 if(req%8==0)x=-n/2;
 int rx=(x+k*3+W)%(W+64)-32,ry=(y+k*5+H)%(H+64)-32;
 return {2*c*PL,P,W,H,(2*c+1)*PL,P,W,H,x,y,rx,ry,n,n,req%2,ord};
}
U expected(int c,const D&d){
 U sum=0;
 for(int i=0;i<d[12];i++){
 int x=d[8]+(c%2?0:i),y=d[9]+(c%2?i:0),rx=d[10]+(c%2?0:i),ry=d[11]+(c%2?i:0);
 int v=pixel(c,0,clamp(x,W),clamp(y,H))-pixel(c,1,clamp(rx,W),clamp(ry,H));
 sum+=d[14]?v*v:v<0?-v:v;
 }
 return sum*d[13];
}
struct Job{int ctx,batch,generation;std::size_t offset;};
struct State{
 int next=0,generation=1;bool pending=false,cancelled=false;
 Clock::time_point ready;
 void issue(int b){require(!cancelled&&!pending&&next==b&&next<4,"not ready");pending=true;}
 void publish(int b,int g){require(!cancelled&&pending&&b==next&&g==generation,"stale/out-of-order publication");pending=false;++next;ready=Clock::now();}
};
struct Slot{
 enum Phase{FREE,PREPARING,INFLIGHT,COMPLETE};
 Phase phase=FREE;D*desc=nullptr;U*out=nullptr;CUdeviceptr di=0,doo=0;
 CUstream up=nullptr,compute=nullptr,down=nullptr;
 std::array<CUevent,6> ev{};std::vector<Job> jobs;int count=0;U ticket=0;
};
struct Engine{
 CUcontext ctx=nullptr;CUmodule mod=nullptr;CUfunction fn=nullptr;CUdeviceptr planes=0;
 CUevent anchor=nullptr;CUstream anchor_stream=nullptr;std::array<Slot,2> slots{};
 int slots_n=1,capacity=0,contexts=0,per=0;U device_bytes=0,pinned_bytes=0,scratch=0;
 bool destroyed=false,closed=false,drained=false;int cleanup_attempts=0;std::vector<std::string> errors;
 void init(const std::vector<char>&cubin,int c,int p,int mode){
 contexts=c;per=p;slots_n=mode==0?1:2;capacity=mode==2?c*p:p;
 require(c>=1&&c<=8&&p>=128&&p<=16384,"bounds");
 CU(cuInit(0));CUdevice dev;int major,minor;
 CU(cuDeviceGet(&dev,0));CU(cuDeviceGetAttribute(&major,CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MAJOR,dev));CU(cuDeviceGetAttribute(&minor,CU_DEVICE_ATTRIBUTE_COMPUTE_CAPABILITY_MINOR,dev));
 require(major==7&&minor==0,"SM70");CU(cuCtxCreate(&ctx,0,dev));CU(cuModuleLoadData(&mod,cubin.data()));CU(cuModuleGetFunction(&fn,mod,"gather_cta"));
 int local,shared;CU(cuFuncGetAttribute(&local,CU_FUNC_ATTRIBUTE_LOCAL_SIZE_BYTES,fn));CU(cuFuncGetAttribute(&shared,CU_FUNC_ATTRIBUTE_SHARED_SIZE_BYTES,fn));
 require(local>=0&&shared>=0,"resource attr");
 U plane_bytes=U(c)*2*PL,slot_bytes=U(capacity)*(sizeof(D)+2*sizeof(U));
 device_bytes=plane_bytes+slots_n*slot_bytes;pinned_bytes=slots_n*slot_bytes;scratch=U(slots_n)*capacity*(128ULL*local+shared);
 require(device_bytes+scratch<=MAX&&pinned_bytes<=MAX,"resource budget");
 std::vector<unsigned char> raw(plane_bytes);
 for(int i=0;i<c;i++)for(int k=0;k<2;k++)for(int y=0;y<H;y++)for(int x=0;x<P;x++)
 raw[(2*i+k)*PL+y*P+x]=x<W?pixel(i,k,x,y):251;
 CU(cuMemAlloc(&planes,plane_bytes));CU(cuMemcpyHtoD(planes,raw.data(),plane_bytes));
 CU(cuStreamCreate(&anchor_stream,CU_STREAM_NON_BLOCKING));CU(cuEventCreate(&anchor,0));CU(cuEventRecord(anchor,anchor_stream));CU(cuEventSynchronize(anchor));
 for(int i=0;i<slots_n;i++){
 auto&s=slots[i];s.jobs.reserve(c);CU(cuMemHostAlloc(reinterpret_cast<void**>(&s.desc),U(capacity)*sizeof(D),0));CU(cuMemHostAlloc(reinterpret_cast<void**>(&s.out),U(capacity)*16,0));
 CU(cuMemAlloc(&s.di,U(capacity)*sizeof(D)));CU(cuMemAlloc(&s.doo,U(capacity)*16));
 CU(cuStreamCreate(&s.up,CU_STREAM_NON_BLOCKING));CU(cuStreamCreate(&s.compute,CU_STREAM_NON_BLOCKING));CU(cuStreamCreate(&s.down,CU_STREAM_NON_BLOCKING));
 for(auto&e:s.ev)CU(cuEventCreate(&e,0));
 }
 }
 void launch(Slot&s){
 require(!closed&&s.phase==Slot::PREPARING&&s.count>0&&s.count<=capacity,"slot ownership");
 s.phase=Slot::INFLIGHT;unsigned count=s.count;void*args[]={&planes,&s.di,&s.doo,&count};
 CU(cuEventRecord(s.ev[0],s.up));CU(cuMemcpyHtoDAsync(s.di,s.desc,U(count)*64,s.up));CU(cuEventRecord(s.ev[1],s.up));
 CU(cuStreamWaitEvent(s.compute,s.ev[1],0));CU(cuEventRecord(s.ev[2],s.compute));CU(cuLaunchKernel(fn,count,1,1,128,1,1,0,s.compute,args,nullptr));CU(cuEventRecord(s.ev[3],s.compute));
 CU(cuStreamWaitEvent(s.down,s.ev[3],0));CU(cuEventRecord(s.ev[4],s.down));CU(cuMemcpyDtoHAsync(s.out,s.doo,U(count)*16,s.down));CU(cuEventRecord(s.ev[5],s.down));
 }
 void complete(Slot&s){require(s.phase==Slot::INFLIGHT,"completion state");CU(cuEventSynchronize(s.ev[5]));s.phase=Slot::COMPLETE;}
 void close(){
 if(closed)return;
 closed=true;
 auto clean=[&](CUresult r,const char*n){++cleanup_attempts;if(r!=CUDA_SUCCESS)errors.push_back(std::string(n)+":"+std::to_string(int(r)));return r==CUDA_SUCCESS;};
 if(ctx){
 drained=clean(cuCtxSynchronize(),"ctx_sync");
 if(drained){
 for(auto&s:slots){for(auto&e:s.ev)if(e)clean(cuEventDestroy(e),"event_destroy");
 for(auto v:{s.up,s.compute,s.down})if(v)clean(cuStreamDestroy(v),"stream_destroy");
 if(s.di)clean(cuMemFree(s.di),"desc_free");
 if(s.doo)clean(cuMemFree(s.doo),"output_free");
 if(s.desc)clean(cuMemFreeHost(s.desc),"pinned_desc_free");
 if(s.out)clean(cuMemFreeHost(s.out),"pinned_output_free");}
 if(anchor)clean(cuEventDestroy(anchor),"anchor_destroy");
 if(anchor_stream)clean(cuStreamDestroy(anchor_stream),"anchor_stream_destroy");
 if(planes)clean(cuMemFree(planes),"plane_free");
 if(mod)clean(cuModuleUnload(mod),"module_unload");
 }
 destroyed=clean(cuCtxDestroy(ctx),"context_destroy");
 }
 }
};
struct Publication{int ctx,batch,generation,slot;U ticket,digest;};
struct Result{std::vector<Publication> publication;std::vector<U> exact_costs;std::vector<int> exact_top;double wall=0,setup=0,prep=0,consume=0,wait=0,cleanup=0,p95=0,h2d=0,kernel=0,d2h=0;int launches=0,batches=0,idle_waits=0;U count=0,bytes=0,checksum=0,device=0,pinned=0,scratch=0;std::vector<std::array<float,6>> timeline;};
Result run(const std::vector<char>&cubin,int c,int req,int size,int mode,const std::vector<U>&exp,int fault=0,bool dump=false){
 auto start=Clock::now();Engine e;Result r;std::string primary,primary_type;bool failed=false;int outstanding=0;
 try{
 int per=req*128;e.init(cubin,c,per,mode);r.setup=ms(start);
 std::array<State,8> st{};for(int i=0;i<c;i++)st[i].ready=Clock::now();
 std::vector<double> latency;latency.reserve(32);U ticket=0;int cursor=0;
 r.timeline.reserve(32);r.publication.reserve(32);
 if(dump){r.exact_costs.resize(U(c)*4*per);r.exact_top.resize(U(c)*4*req*8);}
 while(r.batches<c*4){
  Slot* free=nullptr;for(int i=0;i<e.slots_n;i++)if(e.slots[i].phase==Slot::FREE){free=&e.slots[i];break;}
  std::vector<int> ready;for(int i=0;i<c;i++){int k=(i+cursor)%c;if(!st[k].pending&&st[k].next<4&&!st[k].cancelled){ready.push_back(k);if(mode!=2)break;}}
  if(free&&!ready.empty()){
   auto t=Clock::now();if(fault==4)std::this_thread::sleep_for(std::chrono::milliseconds(1));auto&s=*free;s.phase=Slot::PREPARING;s.jobs.clear();s.count=0;s.ticket=++ticket;
   for(int k:ready){int b=st[k].next;st[k].issue(b);s.jobs.push_back({k,b,st[k].generation,std::size_t(s.count)});
    for(int j=0;j<per;j++){s.desc[s.count]=make_desc(k,b,j,size,s.count);++s.count;}
   }
   cursor=(ready.back()+1)%c;r.prep+=ms(t);e.launch(s);++r.launches;r.count+=s.count;r.bytes+=U(s.count)*80;
   if(fault==1){CUdeviceptr z=0;auto status=cuMemAlloc(&z,0);if(status==CUDA_SUCCESS){if(z)CU(cuMemFree(z));throw std::runtime_error("zero allocation unexpectedly succeeded");}ok(status,"injected_cuMemAlloc_zero");}
   if(fault==2){for(const auto&j:s.jobs)st[j.ctx].cancelled=true;throw std::runtime_error("cancelled_with_inflight_lease");}
   if(fault==3){++st[s.jobs.front().ctx].generation;}
   continue;
  }
  Slot* pending=nullptr;for(int i=0;i<e.slots_n;i++){auto&s=e.slots[i];if(s.phase==Slot::INFLIGHT&&(!pending||s.ticket<pending->ticket))pending=&s;}
  require(pending!=nullptr,"deadlock/no runnable task");
  if(ready.empty())++r.idle_waits;
  auto t=Clock::now();e.complete(*pending);r.wait+=ms(t);t=Clock::now();if(fault==4)std::this_thread::sleep_for(std::chrono::milliseconds(1));
  auto&s=*pending;std::array<float,6> tl{};for(int i=0;i<6;i++)CU(cuEventElapsedTime(&tl[i],e.anchor,s.ev[i]));
  r.timeline.push_back(tl);r.h2d+=tl[1]-tl[0];r.kernel+=tl[3]-tl[2];r.d2h+=tl[5]-tl[4];
  for(const auto&j:s.jobs){
   auto&state=st[j.ctx];require(state.pending&&state.next==j.batch&&state.generation==j.generation&&!state.cancelled,"publication");
   U digest=14695981039346656037ULL;
   for(int k=0;k<per;k++){std::size_t idx=j.offset+k;U v=s.out[2*idx+1];require(s.out[2*idx]==idx&&v==exp[(j.ctx*4+j.batch)*per+k],"device result mismatch");r.checksum+=v;if(dump)r.exact_costs[(j.ctx*4+j.batch)*per+k]=v;for(int i=0;i<8;i++){digest^=(v>>(8*i))&255;digest*=1099511628211ULL;}}
   // Real consumer: stable top 8 by exact cost and ref/y/x, then candidate ordinal.
   for(int q=0;q<req;q++){
    std::array<int,128> ids{};std::iota(ids.begin(),ids.end(),0);
    std::size_t off=j.offset+q*128;
    auto key=[&](int k){const auto&d=s.desc[off+k];return std::tuple(s.out[2*(off+k)+1],d[11],d[10],k);};
    std::partial_sort(ids.begin(),ids.begin()+8,ids.end(),[&](int a,int b){return key(a)<key(b);});
    for(int i=0;i<8;i++){r.checksum+=s.out[2*(off+ids[i])+1]+U(ids[i]);if(dump)r.exact_top[((j.ctx*4+j.batch)*req+q)*8+i]=ids[i];}
   }
   latency.push_back(ms(state.ready));state.publish(j.batch,j.generation);r.publication.push_back({j.ctx,j.batch,j.generation,int(&s-e.slots.data()),s.ticket,digest});++r.batches;
  }
  r.consume+=ms(t);s.phase=Slot::FREE;
 }
 require(r.count==U(c)*4*per&&r.batches==c*4,"work count");
 for(int i=0;i<c;i++)require(st[i].next==4&&!st[i].pending,"unfinished context");
 std::sort(latency.begin(),latency.end());r.p95=latency[(latency.size()*95+99)/100-1];r.device=e.device_bytes;r.pinned=e.pinned_bytes;r.scratch=e.scratch;
 }catch(const std::exception&x){failed=true;primary=x.what();primary_type=typeid(x).name();for(const auto&s:e.slots)if(s.phase==Slot::INFLIGHT||s.phase==Slot::COMPLETE)outstanding+=int(s.jobs.size());}
 auto t=Clock::now();e.close();r.cleanup=ms(t);r.wall=ms(start);
 if(failed||!e.errors.empty()){
 std::cerr<<"FAIL first="<<(failed?primary:e.errors.front())<<" context_destroyed="<<e.destroyed<<" quarantined="<<!e.destroyed<<" cleanup_errors="<<e.errors.size()<<" first_type="<<(failed?primary_type:"cleanup")<<" outstanding_leases="<<outstanding<<" published="<<r.batches<<" drain_verified="<<e.drained<<" cleanup_attempts="<<e.cleanup_attempts<<'\n';
 for(const auto&x:e.errors)std::cerr<<"cleanup "<<x<<'\n';
 throw std::runtime_error("run failure");
 }
 require(e.destroyed,"context not destroyed");return r;
}
void print(int c,int req,int n,int mode,int rep,const Result&r){
 std::cout<<"{\"contexts\":"<<c<<",\"requests\":"<<req<<",\"block\":"<<n<<",\"mode\":"<<mode<<",\"repeat\":"<<rep<<",\"wall_ms\":"<<r.wall<<",\"setup_ms\":"<<r.setup<<",\"prep_ms\":"<<r.prep<<",\"consume_ms\":"<<r.consume<<",\"wait_ms\":"<<r.wait<<",\"cleanup_ms\":"<<r.cleanup<<",\"p95_ms\":"<<r.p95<<",\"h2d_ms_sum\":"<<r.h2d<<",\"kernel_ms_sum\":"<<r.kernel<<",\"d2h_ms_sum\":"<<r.d2h<<",\"launches\":"<<r.launches<<",\"batches\":"<<r.batches<<",\"candidates\":"<<r.count<<",\"bytes\":"<<r.bytes<<",\"checksum\":"<<r.checksum<<",\"idle_waits\":"<<r.idle_waits<<",\"explicit_device\":"<<r.device<<",\"pinned\":"<<r.pinned<<",\"scratch\":"<<r.scratch<<",\"timeline\":[";
 for(std::size_t i=0;i<r.timeline.size();i++){if(i)std::cout<<',';std::cout<<'[';for(int j=0;j<6;j++){if(j)std::cout<<',';std::cout<<r.timeline[i][j];}std::cout<<']';}
 std::cout<<"],\"publication\":[";
 for(std::size_t i=0;i<r.publication.size();i++){const auto&p=r.publication[i];if(i)std::cout<<',';std::cout<<'['<<p.ctx<<','<<p.batch<<','<<p.generation<<','<<p.slot<<','<<p.ticket<<",\""<<p.digest<<"\"]";}
 std::cout<<"],\"seed\":"<<seed;
 if(!r.exact_costs.empty()){
 std::cout<<",\"costs\":[";for(std::size_t i=0;i<r.exact_costs.size();i++){if(i)std::cout<<',';std::cout<<r.exact_costs[i];}
 std::cout<<"],\"top8\":[";for(std::size_t i=0;i<r.exact_top.size();i++){if(i)std::cout<<',';std::cout<<r.exact_top[i];}std::cout<<']';
 }
 std::cout<<"}\n"<<std::flush;
}
int main(int argc,char**argv){
 try{
 if(argc==2&&std::string(argv[1])=="state-test"){
 int cases=0;auto rejected=[&](auto f){bool caught=false;try{f();}catch(const std::runtime_error&){caught=true;}require(caught,"invalid state accepted");++cases;};
 State s;s.ready=Clock::now();rejected([&]{s.issue(1);});s.issue(0);
 rejected([&]{s.issue(0);});rejected([&]{s.publish(1,1);});rejected([&]{s.publish(0,2);});
 s.publish(0,1);rejected([&]{s.publish(0,1);});s.issue(1);s.cancelled=true;rejected([&]{s.publish(1,1);});rejected([&]{s.issue(2);});
 std::cout<<"STATE_TEST_PASS "<<cases<<'\n';return 0;}
 require(argc==5||argc==6||argc==8,"usage: pipeline cubin contexts requests block [fault|verify mode seed]");
 auto number=[](const char*x){std::string s=x;std::size_t p=0;int v=std::stoi(s,&p);require(p==s.size()&&!s.empty()&&std::all_of(s.begin(),s.end(),[](char ch){return ch>='0'&&ch<='9';}),"integer argument");return v;};
 int c=number(argv[2]),req=number(argv[3]),n=number(argv[4]);require((c==1||c==2||c==4||c==8)&&(req==8||req==32||req==128)&&(n==16||n==64),"matrix");
 std::ifstream in(argv[1],std::ios::binary|std::ios::ate);auto sz=in.tellg();require(sz>0&&sz<=4*1024*1024,"cubin size");std::vector<char> cubin(static_cast<std::size_t>(sz));in.seekg(0);in.read(cubin.data(),sz);require(bool(in),"cubin read");
 if(argc==8){require(std::string(argv[5])=="verify","verify option");seed=number(argv[7]);require(seed>=0&&seed<=100000,"seed cap");}
 int per=req*128;std::vector<U> exp(U(c)*4*per);
 for(int k=0;k<c;k++)for(int b=0;b<4;b++)for(int j=0;j<per;j++)exp[(k*4+b)*per+j]=expected(k,make_desc(k,b,j,n,j));
 if(argc==6){std::string opt=argv[5];int k=opt=="fault"?1:opt=="cancel"?2:opt=="stale"?3:opt=="delay"?4:0;require(k!=0,"fault option");auto r=run(cubin,c,req,n,1,exp,k,k==4);if(k==4){print(c,req,n,1,0,r);return 0;}return 1;}
 if(argc==8){int mode=number(argv[6]);require(mode>=0&&mode<=2,"mode");auto r=run(cubin,c,req,n,mode,exp,false,true);print(c,req,n,mode,0,r);return 0;}
 U check=0;for(int mode=0;mode<3;mode++){for(int rep=-1;rep<3;rep++){auto r=run(cubin,c,req,n,mode,exp);if(mode==0&&rep==-1)check=r.checksum;require(r.checksum==check,"cross-mode checksum");if(rep>=0)print(c,req,n,mode,rep,r);}}
 std::cout<<"E03_MATRIX_PASS\n";return 0;
 }catch(const std::exception&e){std::cerr<<"TERMINAL "<<e.what()<<'\n';return 1;}
}
