// G07 diagnostic only: native OpenMP dispatch of the accepted CPU comparator.
#include <cstdint>
#include <cstddef>
#include <omp.h>
#include <sched.h>
extern "C" int cpu_metric(const std::uint8_t*,std::size_t,const std::uint32_t*,std::uint64_t*,std::uint32_t,int);
extern "C" int parallel_metric(const std::uint8_t* data,std::size_t size,const std::uint32_t* desc,std::uint64_t* out,std::uint32_t count,int threads){
 if(threads<1||threads>16||count>16384||count<static_cast<unsigned>(threads))return 1;
 int bad=0;omp_set_dynamic(0);
 #pragma omp parallel num_threads(threads) reduction(|:bad)
 {
  int k=omp_get_thread_num();int actual=omp_get_num_threads();
  if(actual!=threads||sched_getcpu()!=k)bad|=2;
  auto lo=count*static_cast<unsigned>(k)/static_cast<unsigned>(actual);
  auto hi=count*static_cast<unsigned>(k+1)/static_cast<unsigned>(actual);
  bad|=cpu_metric(data,size,desc+4*lo,out+lo,hi-lo,1);
 }
 return bad;
}

