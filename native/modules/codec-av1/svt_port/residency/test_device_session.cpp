#include "device_session.hpp"
#include <iostream>
using namespace r9svt;using namespace hetero;
static void need(bool v,const char*m){if(!v)throw std::logic_error(m);}
template<class F>void reject(F f){bool ok=false;try{f();}catch(const std::exception&){ok=true;}need(ok,"expected rejection");}
struct DummyProvider:std::enable_shared_from_this<DummyProvider>{bool ready=true;bool idle()const{return ready;}};
int main(){try{
 CudaDriver d;auto live=reinterpret_cast<int(*)()>(dlsym(d.lib,"r9_fake_live"));auto reset=reinterpret_cast<void(*)(int)>(dlsym(d.lib,"r9_fake_reset"));auto fail_sync=reinterpret_cast<void(*)(int)>(dlsym(d.lib,"r9_fake_sync_fail"));
 need(live&&reset&&fail_sync,"test DSO required");
 ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=65536;p.admitted[Resource::host_bytes]=65536;p.admitted[Resource::pinned_bytes]=32768;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=2;
 std::array<LaneSpec,2> ls{{{4096,4096},{8192,8192}}};std::array<uint64_t,1> fs{16384};const char image[]="test PTX";
 std::array<ModuleSpec,2> mods{{{{image,sizeof(image)},{"hme","fullpel"}},{{image,sizeof(image)},{"rdoq","fused"}}}};
 auto open=[&]{return DeviceSession::open(d,123,p,ls,fs,4096,0,mods);};
 // 1 context + 2 modules + 2 lanes * (device,pin,stream,event).
 for(int i=1;i<=11;i++){reset(i);reject(open);need(live()==0,"partial initialization leak");}
 reset(0);auto denied=p;denied.gpu_admitted=false;reject([&]{DeviceSession::open(d,123,denied,ls,fs,4096,0,mods);});need(live()==0,"unadmitted context");
 auto duplicate=mods;duplicate[1].functions={"hme"};reject([&]{DeviceSession::open(d,123,p,ls,fs,4096,0,duplicate);});need(live()==0,"duplicate module context");
 auto s=open();need(live()==11&&s->function("hme"),"open");
 auto factory=[](LaneView v){need(v.device&&v.pinned&&v.stream&&v.event,"lane backing");return std::make_unique<DummyProvider>();};
 auto a=s->attach<DummyProvider>(0,factory);auto b=s->attach<DummyProvider>(1,factory);need(a->shared_from_this()==a,"provider shared ownership");reject([&]{s->attach<DummyProvider>(0,factory);});need(!s->close(),"live borrower close");
 auto callback=a;a.reset();need(!s->close(true),"callback close");callback.reset();auto c=s->attach<DummyProvider>(0,factory);c.reset();b.reset();
 auto frame=s->acquire_frame(0,1,1024);need(frame&&live()==12,"frame lease");reject([&]{s->acquire_frame(0,2,1024);});reject([&]{s->retire_frame(0,2);});need(!s->close(),"live frame close");
 s->retire_frame(0,1);reject([&]{s->acquire_frame(0,1,1024);});need(s->acquire_frame(0,2,1024)==frame,"physical reuse");s->retire_frame(0,2);
 fail_sync(1);need(!s->close()&&s->quarantined()&&live()==12,"failed drain freed backing");fail_sync(0);need(s->close()&&live()==0&&s->backing_stats().allocated_device==0&&s->backing_stats().allocated_pinned==0,"clean release");
 reset(0);auto x=open();auto bad=x->attach<DummyProvider>(0,factory);bad->ready=false;bad.reset();reject([&]{x->attach<DummyProvider>(0,factory);});need(!x->close()&&x->close(true)&&live()==0,"poisoned provider abort");
 reset(0);auto lifetime=open();std::weak_ptr<DeviceSession> weak=lifetime;auto retained=lifetime->attach<DummyProvider>(0,factory);lifetime.reset();need(!weak.expired()&&live()==11,"provider did not retain session");retained.reset();need(weak.expired()&&live()==0,"weak registry ownership cycle");
 std::cout<<"SESSION_TEST_DOUBLE_PASS partial_failures=11 lanes=2 frame_reuse=1 stale_rejected=1 failed_drain_preserved=1 session_lifetime=1 admission_duplicate_rejected=1 terminal_handles="<<live()<<"\n";return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}
