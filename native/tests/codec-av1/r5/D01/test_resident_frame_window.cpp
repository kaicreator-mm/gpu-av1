#include "resident_frame_window.hpp"
#include <cassert>
#include <iostream>
using gav1::d01::ResidentFrameWindow;
using Bytes=std::vector<uint8_t>;
void complete(ResidentFrameWindow& w){for(unsigned i=0;i<300;++i)w.wave();w.end();}
template<class F> void rejects(F f){bool rejected=false;try{f();}catch(const std::runtime_error&){rejected=true;}assert(rejected);}
int main(){
    Bytes a(ResidentFrameWindow::frame_bytes,1),b(a);b.back()=2;
    {ResidentFrameWindow w(4);assert(!w.begin(a));complete(w);assert(w.begin(a));complete(w);assert(!w.begin(b));complete(w);assert(w.begin(b));complete(w);assert(w.frames()==4&&w.reuses()==2&&w.ready_to_close());rejects([&]{w.begin(b);});assert(!w.ready_to_close());}
    {ResidentFrameWindow w(2);assert(!w.begin(a));rejects([&]{w.end();});assert(!w.ready_to_close());}
    {ResidentFrameWindow w(2);w.begin(a);for(int i=0;i<300;++i)w.wave();rejects([&]{w.wave();});assert(!w.ready_to_close());}
    {ResidentFrameWindow w(2);w.begin(a);rejects([&]{w.begin(b);});assert(!w.ready_to_close());}
    {ResidentFrameWindow w(2);rejects([&]{w.wave();});assert(!w.ready_to_close());}
    {ResidentFrameWindow w(2);rejects([&]{w.begin(std::span<const uint8_t>(a).first(1));});assert(!w.ready_to_close());}
    {ResidentFrameWindow w(2);w.begin(a);complete(w);a[0]=3;assert(!w.begin(a));complete(w);assert(w.reuses()==0&&w.ready_to_close());}
    {ResidentFrameWindow w(4);w.begin(a);complete(w);assert(w.ready_to_close());w.fail();assert(!w.ready_to_close());}
    std::cout<<"RESIDENT_FRAME_WINDOW 8/8 PASS\n";
}
