#include "hetero/performance_monitor.hpp"
#include <sstream>
#include <thread>
#include <iostream>
using namespace hetero;
int main(){
    PerformanceMonitor m(2,1,2);
    std::thread t([&]{m.record(1,7,HpmKind::worker_begin,3);m.record(1,7,HpmKind::worker_end,20);});
    m.record(0,7,HpmKind::submit,1);m.record(0,7,HpmKind::final_proof);m.record(0,8,HpmKind::ready);
    t.join();
    std::ostringstream s;m.csv(s);
    if(m.size()!=4||m.dropped()!=1||s.str().find(",7,9,3")==std::string::npos)return 1;
    std::cout<<"bounded per-lane HPM export and overflow PASS\n";
}
