#include "ordered_pair_stream.hpp"
#include <atomic>
#include <array>
#include <chrono>
#include <iostream>
#include <thread>
using namespace gav1::cli;
using namespace std::chrono_literals;
void check(bool b){if(!b)throw std::runtime_error("contract assertion");}
// Force compilation/link of the real provider entry, without invoking CUDA.
auto* volatile resident_entry=&resident_pairs;
int main(){
    check(resident_entry!=nullptr);
    std::array<std::thread::id,3> owner{};
    std::vector<size_t> order;
    std::atomic<unsigned> live{},peak{},closed{};
    auto r=ordered_pairs<size_t>(9,3,[&](size_t i){owner[i]=std::this_thread::get_id();},
        [&](size_t lane,size_t item){
            check(owner[lane]==std::this_thread::get_id());
            auto n=++live;auto old=peak.load();while(n>old&&!peak.compare_exchange_weak(old,n)){}
            if(item==0)std::this_thread::sleep_for(20ms);
            return item;
        },[&](size_t item,size_t result){
            check(item==result&&item==order.size());
            order.push_back(item);--live;
        },[&](size_t lane){check(owner[lane]==std::this_thread::get_id());++closed;});
    check(r.completed==9&&order.size()==9&&peak<=3&&peak>=2&&!live&&closed==3);
    for(unsigned fault=0;fault<3;++fault){
        closed=0;order.clear();bool failed=false;
        try{
            ordered_pairs<size_t>(9,3,[&](size_t lane){
                if(fault==0&&lane==1)throw std::runtime_error("enter failure");
            },[&](size_t,size_t item){
                if(item==0)std::this_thread::sleep_for(10ms);
                if(fault==1&&item==1)throw std::runtime_error("encode failure");
                return item;
            },[&](size_t item,size_t){
                check(item==order.size());
                if(fault==2&&item==1)throw std::runtime_error("sink failure");
                order.push_back(item);
            },[&](size_t){++closed;});
        }catch(const std::exception&){failed=true;}
        check(failed&&closed==3&&order.size()<9);
        if(fault==2)check(order.size()==1);
    }
    // A null context is refused before any provider construction.
    bool refused=false;try{resident_pairs(2,1,640,384,"unused",{},"unused",{}, {}, {},false);}
    catch(const std::runtime_error&){refused=true;}
    check(refused);
    std::cout<<"PASS ordered persistent lanes, bounded credit, enter/encode/sink failure, null-context refusal\n";
}
