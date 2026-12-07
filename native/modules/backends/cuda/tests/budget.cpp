#include "hetero/cuda_budget.hpp"
#include <iostream>
#include <stdexcept>
using namespace hetero;
void check(bool b){if(!b)throw std::runtime_error("budget invariant");}
int main(){
    auto cost=[](unsigned n){return CudaBatchCost{n*1000ULL,n*500ULL,n*200ULL,n*300ULL};};
    auto a=choose_cuda_layout({1000000,1000000,1000000,2,32},0,cost);
    check(a&&a->slots==2&&a->groups==32&&a->device==108800&&a->pinned==96000&&a->scratch==19200);
    auto b=choose_cuda_layout({26000,16000,5000,4,32},6000,cost);
    check(b&&b->device+b->scratch<=26000&&b->pinned<=16000&&b->scratch<=5000);
    check(b->slots*b->groups==10&&b->slots==2&&b->groups==5);
    check(!choose_cuda_layout({5999,16000,5000,4,32},6000,cost));
    check(!choose_cuda_layout({8000,1,1000,4,32},6000,cost));
    check(!choose_cuda_layout({8000,8000,1000,9,32},0,cost));
    auto over=[](unsigned){return CudaBatchCost{UINT64_MAX,1,0,1};};
    check(!choose_cuda_layout({UINT64_MAX,UINT64_MAX,UINT64_MAX,8,32},0,over));
    std::cout<<"neutral CUDA layout capacity/pressure/overflow PASS\n";
}
