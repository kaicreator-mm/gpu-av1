#include "bounded_group.hpp"
#include <array>
#include <atomic>
#include <barrier>
#include <iostream>
#include <stdexcept>
using namespace hetero;
void need(bool ok){if(!ok)throw std::runtime_error("contract");}
int main(){
    GroupCapacity c{32,8,6,16,1024,512,256,128,64,32};
    need(bounded_group_lanes(c)==6);
    c.device=127;need(bounded_group_lanes(c)==1);
    c.device=63;need(bounded_group_lanes(c)==0);
    c.device=512;c.pinned_per_lane=0;need(bounded_group_lanes(c)==0);
    c.pinned_per_lane=32;c.work=2;need(bounded_group_lanes(c)==2);
    for(std::size_t n:{1u,2u,4u,8u}){
        for(int repeat=0;repeat<20;++repeat){
            std::array<std::atomic<unsigned>,32> seen{};
            std::barrier gate(static_cast<std::ptrdiff_t>(n));
            auto r=run_bounded_group(seen.size(),n,[](auto){},[&](auto,auto item){
                ++seen[item];if(item<n)gate.arrive_and_wait();
            });
            need(!r.failed&&r.started==32&&r.completed==32&&r.peak_active==n);
            for(auto& x:seen)need(x==1);
        }
    }
    auto bad=run_bounded_group(20,1,[](auto){},[](auto,auto item){if(item==3)throw std::runtime_error("injected");});
    need(bad.failed&&bad.error&&bad.started==4&&bad.completed==3&&bad.peak_active==1);
    std::barrier fault_gate(4);
    std::atomic<unsigned> left{};
    auto group=run_bounded_group(20,4,[](auto){},[&](auto,auto item){
        fault_gate.arrive_and_wait();++left;throw std::runtime_error(item==0?"first":"peer");
    });
    need(group.failed&&group.error&&group.started==4&&group.completed==0&&group.peak_active==4&&left==4);
    auto enter=run_bounded_group(4,1,[](auto){throw std::runtime_error("enter");},[](auto,auto){need(false);});
    need(enter.failed&&enter.started==0&&enter.completed==0);
    bool invalid=false;try{run_bounded_group(1,2,[](auto){},[](auto,auto){});}catch(const std::invalid_argument&){invalid=true;}
    need(invalid);
    std::array<std::thread::id,4> owners{};
    std::atomic<unsigned> retired{};
    auto cleanup=run_bounded_group(32,4,[&](auto lane){owners[lane]=std::this_thread::get_id();},
        [&](auto lane,auto){need(owners[lane]==std::this_thread::get_id());},
        [&](auto lane){need(owners[lane]==std::this_thread::get_id());++retired;});
    need(!cleanup.failed&&cleanup.completed==32&&retired==4);
    retired=0;
    auto enter_cleanup=run_bounded_group(4,1,[](auto){throw std::runtime_error("enter");},[](auto,auto){need(false);},[&](auto){++retired;});
    need(enter_cleanup.failed&&enter_cleanup.started==0&&retired==1);
    auto leave_fault=run_bounded_group(4,1,[](auto){},[](auto,auto){},[](auto){throw std::runtime_error("leave");});
    need(leave_fault.failed&&leave_fault.completed==4&&leave_fault.error&&leave_fault.cleanup_failures==1);
    retired=0;
    auto task_cleanup=run_bounded_group(4,1,[](auto){},[](auto,auto){throw std::runtime_error("task");},[&](auto){++retired;});
    need(task_cleanup.failed&&task_cleanup.started==1&&retired==1);
    auto both=run_bounded_group(4,1,[](auto){},[](auto,auto){throw std::runtime_error("task");},[](auto){throw std::runtime_error("leave");});
    need(both.failed&&both.cleanup_failures==1&&both.error);
    std::cout<<"capacity_cases=5 successful_groups=80 tasks=2560 serial_fault=PASS concurrent_fault=PASS enter_fault=PASS invalid_scope=PASS owner_cleanup=PASS enter_cleanup=PASS leave_fault=PASS task_cleanup=PASS combined_cleanup_failure=PASS\n";
}
