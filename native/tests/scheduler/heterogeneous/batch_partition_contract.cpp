#include "hetero/batch_partition.hpp"
#include <array>
#include <iostream>
using namespace hetero;
void need(bool b){if(!b)throw std::logic_error("partition contract");}
int main(){try{
    std::array<BatchAtom,8> a{{{1,2,64,1,8,true},{1,1,16,1,8,false},{1,2,64,1,8,true},{1,2,32,1,8,true},{2,2,64,1,8,true},{1,2,64,2,8,true},{1,2,64,1,8,true},{1,1,16,1,8,false}}};
    auto b=partition_batches(a,16);
    need(b==std::vector<std::vector<size_t>>{{0,2},{1},{3},{4},{5},{6},{7}});
    auto c=partition_batches(a,24);
    need(c==std::vector<std::vector<size_t>>{{0,2,6},{1},{3},{4},{5},{7}});
    bool rejected=false;try{partition_batches(a,7);}catch(const std::logic_error&){rejected=true;}need(rejected);
    a[0].units=0;rejected=false;try{partition_batches(a,24);}catch(const std::logic_error&){rejected=true;}need(rejected);
    std::cout<<"batch partition contracts PASS\n";return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
