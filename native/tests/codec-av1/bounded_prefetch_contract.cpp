#include "bounded_prefetch.hpp"
#include <atomic>
#include <cstdio>
#include <iostream>
#include <memory>
using namespace hetero;
void need(bool x){if(!x)throw std::runtime_error("contract");}
int main(){
    constexpr unsigned count=64,extent=4096;
    auto close_file=[](FILE* f){std::fclose(f);};
    std::unique_ptr<FILE,decltype(close_file)> file(std::tmpfile(),close_file);need(bool(file));
    std::vector<uint8_t> block(extent);
    for(unsigned i=0;i<count;++i){std::fill(block.begin(),block.end(),uint8_t(i));need(std::fwrite(block.data(),1,extent,file.get())==extent);}
    need(std::fflush(file.get())==0);std::rewind(file.get());
    std::atomic<unsigned> next{},done{};
    BoundedPrefetch ring(count,extent,8,8*extent,[&](auto,auto out){need(std::fread(out.data(),1,out.size(),file.get())==out.size());});
    std::vector<std::jthread> workers;
    for(unsigned lane=0;lane<4;++lane)workers.emplace_back([&]{for(;;){auto i=next.fetch_add(1);if(i>=count)return;ring.with_item(i,[&](auto bytes){need(bytes.size()==extent&&std::all_of(bytes.begin(),bytes.end(),[&](auto v){return v==i;}));++done;});}});
    workers.clear();auto stats=ring.finish(true);need(done==count&&stats.loaded==count&&stats.consumed==count&&stats.allocated_bytes==8*extent&&stats.peak_occupied<=8&&stats.peak_readers<=4);
    std::atomic<bool> reading{},overlap{};
    std::mutex m;std::condition_variable cv;bool next_loaded=false;
    BoundedPrefetch two(3,32,2,64,[&](auto i,auto out){
        if(i==1){std::unique_lock lock(m);cv.wait(lock,[&]{return reading.load();});overlap=true;next_loaded=true;cv.notify_all();}
        std::fill(out.begin(),out.end(),uint8_t(i));
    });
    two.with_item(0,[&](auto b){std::unique_lock lock(m);reading=true;cv.notify_all();cv.wait(lock,[&]{return next_loaded;});need(b[0]==0);});
    two.with_item(1,[](auto b){need(b[0]==1);});two.with_item(2,[](auto b){need(b[0]==2);});
    need(overlap&&two.finish(true).peak_occupied==2);
    BoundedPrefetch read_fail(4,8,1,8,[](auto i,auto b){if(i==1)throw std::runtime_error("read");b[0]=0;});
    read_fail.with_item(0,[](auto){});bool rejected=false;
    try{read_fail.with_item(1,[](auto){});}catch(const std::runtime_error&){rejected=true;}need(rejected&&read_fail.finish(false).failed);
    BoundedPrefetch use_fail(4,8,1,8,[](auto,auto){});rejected=false;
    try{use_fail.with_item(0,[](auto){throw std::runtime_error("use");});}catch(const std::runtime_error&){rejected=true;}need(rejected&&use_fail.finish(false).failed);
    BoundedPrefetch full(64,8,1,8,[](auto,auto){});need(full.finish(false).cancelled);
    BoundedPrefetch duplicate(1,8,1,8,[](auto,auto){});duplicate.with_item(0,[](auto){});rejected=false;
    try{duplicate.with_item(0,[](auto){});}catch(const std::logic_error&){rejected=true;}need(rejected);duplicate.finish(true);
    rejected=false;try{BoundedPrefetch bad(4,8,2,15,[](auto,auto){});}catch(const std::invalid_argument&){rejected=true;}need(rejected);
    std::cout<<"file=262144 bytes, 64 distinct items, 4 readers, 32768-byte ring, double-buffer overlap, 5 negative contracts PASS\n";
}
