// CPU cost of the pinned extracted complete optimize_b on real captures.
// Same inputs/algorithm as R9 CUDA, not a claim of measuring the original
// SVT in-context function or its internal accumulated rate/dist variables.
#include "rdoq_generated.hpp"
#include <algorithm>
#include <array>
#include <barrier>
#include <chrono>
#include <cstdio>
#include <fstream>
#include <stdexcept>
#include <thread>
#include <vector>
static void need(bool b,const char*m){if(!b)throw std::runtime_error(m);}
template<class T>void get(std::ifstream&f,T*p,size_t n){need(bool(f.read(reinterpret_cast<char*>(p),n*sizeof(T))),"truncated");}
struct Job{Txb j;std::vector<TranLow>c,q,d,qe,de;std::vector<int16_t>scan;std::vector<uint8_t>iq;int16_t dq[2];LvMapCoeffCost rate;LvMapEobCost ec;uint16_t expected;};
struct Result{std::vector<TranLow>q,d;uint16_t e;};
static void run(const Job&j,Result&r){
 std::copy(j.q.begin(),j.q.end(),r.q.begin());std::copy(j.d.begin(),j.d.end(),r.d.begin());r.e=j.j.eob;
 optimize(j.j,j.c.data(),r.q.data(),r.d.data(),&r.e,j.scan.data(),j.dq,j.j.has_iq?j.iq.data():nullptr,&j.rate,&j.ec);
}
static bool eq(const Job&j,const Result&r){return r.q==j.qe&&r.d==j.de&&r.e==j.expected;}
static void bench(const std::vector<Job>&jobs,const char*panel,unsigned workers){
 constexpr unsigned reps=64;std::vector<Result>out;uint64_t coeffs=0;
 for(auto&j:jobs){out.push_back({j.q,j.d,0});coeffs+=j.j.n;}
 std::barrier gate(int(workers)+1);std::vector<std::thread>pool;
 for(unsigned w=0;w<workers;++w)pool.emplace_back([&,w]{for(unsigned k=0;k<=reps;++k){gate.arrive_and_wait();for(size_t i=w;i<jobs.size();i+=workers)run(jobs[i],out[i]);gate.arrive_and_wait();}});
 std::vector<double>us;unsigned checked=0;
 for(unsigned k=0;k<=reps;++k){
  auto t=std::chrono::steady_clock::now();gate.arrive_and_wait();gate.arrive_and_wait();auto end=std::chrono::steady_clock::now();
  if(k)us.push_back(std::chrono::duration<double,std::micro>(end-t).count());
  for(size_t i=0;i<jobs.size();++i){if(!eq(jobs[i],out[i]))std::abort();++checked;}
 }
 for(auto&t:pool)t.join();
 std::sort(us.begin(),us.end());
 printf("CPU_EXTRACTED_RDOQ panel=%s workers=%u jobs=%zu coeffs=%llu reps=%u checked=%u median_us=%.3f p95_us=%.3f min_us=%.3f\n",panel,workers,jobs.size(),(unsigned long long)coeffs,reps,checked,(us[31]+us[32])/2,us[60],us.front());
}
int main(int argc,char**argv){try{
 need(argc==3,"usage: bbb-txb.bin misty-txb.bin");unsigned total=0;
 for(int p=1;p<3;++p){std::ifstream f(argv[p],std::ios::binary);need(bool(f),"open");std::vector<Job>jobs;
  while(f.peek()!=EOF){uint64_t id;std::array<uint32_t,27>h;get(f,&id,1);get(f,h.data(),27);need(h[0]==0x54583931&&h[1]==1&&h[2]&&h[2]<=1024&&h[3]&&h[3]<=h[2]&&h[24]==sizeof(LvMapCoeffCost)&&h[25]==sizeof(LvMapEobCost),"header");
   unsigned n=h[2];Job j{};j.j={n,h[3],h[5],h[6],h[7],h[8],h[9],h[10],h[11],h[12],h[13],int32_t(h[14]),int32_t(h[15]),h[16],h[17],h[18],h[19],h[26]};
   j.c.resize(n);j.q.resize(n);j.d.resize(n);j.qe.resize(n);j.de.resize(n);j.scan.resize(n);j.iq.resize(n);j.expected=h[4];
   get(f,j.c.data(),n);get(f,j.q.data(),n);get(f,j.d.data(),n);get(f,j.scan.data(),n);get(f,j.dq,2);get(f,j.iq.data(),n);get(f,&j.rate,1);get(f,&j.ec,1);get(f,j.qe.data(),n);get(f,j.de.data(),n);
   need(j.j.tx_size<19&&j.j.tx_type<16&&j.j.plane<2&&j.j.is_inter<2&&j.j.txb_skip_context>=0&&j.j.txb_skip_context<13&&j.j.dc_sign_context>=0&&j.j.dc_sign_context<3,"context");
   Result r{j.q,j.d,0};run(j,r);need(eq(j,r),"native output mismatch");jobs.push_back(std::move(j));++total;
  }
  need(jobs.size()==255,"panel coverage");for(unsigned workers:{1u,2u})bench(jobs,p==1?"bbb":"misty",workers);
 }
 need(total==510,"coverage");printf("CPU_EXTRACTED_RDOQ_EXACT %u/%u\n",total,total);return 0;
 }catch(const std::exception&e){fprintf(stderr,"%s\n",e.what());return 1;}}
