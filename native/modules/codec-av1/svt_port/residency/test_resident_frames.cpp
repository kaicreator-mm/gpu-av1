#include "typed_device_session.hpp"
#include <iostream>
using namespace r9svt;using namespace hetero;
static void need(bool v,const char*m){if(!v)throw std::logic_error(m);}
template<class F>void reject(F f){bool caught=false;try{f();}catch(const std::exception&){caught=true;}need(caught,"expected rejection");}
struct Done:CompletionEvent{Done(const Operation&o):CompletionEvent(o){}EventStatus poll()override{return EventStatus::complete;}bool quiesce()noexcept override{return true;}};
int main(){try{
 CudaDriver d;auto live=reinterpret_cast<int(*)()>(dlsym(d.lib,"r9_fake_live"));auto transfer=reinterpret_cast<void(*)(int)>(dlsym(d.lib,"r9_fake_transfer"));need(live&&transfer,"isolated fake required");
 std::array<LaneRequest,2> req{{{LaneKind::upload,8192},{LaneKind::hme,8}}};std::array<uint64_t,1> frames{8192};
 const char image[]="test PTX";std::array<ModuleSpec,1> mods{{{{image,sizeof(image)},{"r9_me_small","r9_me_large"}}}};
 ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=65536;p.admitted[Resource::pinned_bytes]=32768;p.admitted[Resource::host_bytes]=65536;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=2;
 auto s=TypedDeviceSession::open(d,42,p,req,frames,4096,0,mods);auto u=s->upload(0);
 Credits charge{};charge[Resource::task_slots]=charge[Resource::event_slots]=1;CreditLedger ledger(p.admitted);
 std::vector<uint8_t> data(8192);for(size_t i=0;i<data.size();i++)data[i]=uint8_t(i*73);
 auto native=std::make_shared<int>(1);std::weak_ptr<int> hold=native;auto op=ledger.operation(1),reader=ledger.operation(2);
 transfer(1);u->prepare(0,1,data,native,op);native.reset();need(!hold.expired(),"native hold");
 reject([&]{u->acquire_reader(0,1,reader);});reject([&]{s->retire_frame(0,1);});
 auto t=ledger.admit(charge,op);need(bool(t),"admit");auto event=u->submit(op);
 need(event->poll()==EventStatus::pending,"pending");reject([&]{u->acquire_reader(0,1,reader);});
 auto proof=event->proof();need(bool(proof),"upload proof");u->publish(*proof);ledger.complete(*t,*proof);event.reset();
 auto view=u->acquire_reader(0,1,reader);need(view.binding.bytes==8192&&view.binding.session==42&&std::memcmp(reinterpret_cast<void*>(view.device),data.data(),data.size())==0,"resident bytes");
 auto rt=ledger.admit(charge,reader);need(bool(rt),"reader admit");Done done(reader);auto rp=done.proof();need(bool(rp),"reader proof");
 u->seal(0,1);u->commit(0,1);reject([&]{u->retire(0,1);});reject([&]{u->release_reader(0,1,reader,*proof);});
 u->release_reader(0,1,reader,*rp);ledger.complete(*rt,*rp);u->retire(0,1);need(hold.expired()&&u->idle()&&ledger.used()==Credits{},"retirement");
 auto op2=ledger.operation(3);auto n2=std::make_shared<int>(2);reject([&]{u->prepare(0,1,data,n2,op2);});
 reject([&]{u->prepare(0,2,std::span<const uint8_t>{},n2,op2);});std::vector<uint8_t> oversize(8193);reject([&]{u->prepare(0,2,oversize,n2,op2);});
 auto shorter=std::span<const uint8_t>(data).first(4096);u->prepare(0,2,shorter,n2,op2);auto t2=ledger.admit(charge,op2);need(bool(t2),"admit2");auto e2=u->submit(op2);need(e2->poll()==EventStatus::pending,"pending2");auto p2=e2->proof();need(bool(p2),"proof2");reject([&]{u->publish(*proof);});u->publish(*p2);ledger.complete(*t2,*p2);e2.reset();
 auto r2=ledger.operation(4);auto v2=u->acquire_reader(0,2,r2);need(v2.device==view.device&&v2.binding.bytes==shorter.size()&&std::memcmp(reinterpret_cast<void*>(v2.device),shorter.data(),shorter.size())==0,"physical reuse with logical extent");auto tr2=ledger.admit(charge,r2);Done d2(r2);auto pr2=d2.proof();u->release_reader(0,2,r2,*pr2);ledger.complete(*tr2,*pr2);u->seal(0,2);u->commit(0,2);u->retire(0,2);
 auto op3=ledger.operation(5);auto n3=std::make_shared<int>(3);std::weak_ptr<int> hold3=n3;u->prepare(0,3,data,n3,op3);n3.reset();transfer(0);auto t3=ledger.admit(charge,op3);auto e3=u->submit(op3);need(!e3->proof()&&e3->quiesce(),"failed upload");ledger.quarantine(*t3);e3.reset();reject([&]{u->acquire_reader(0,3,ledger.operation(6));});u.reset();need(!hold3.expired()&&!s->close(),"hold retained until abort");
 need(s->close(true)&&hold3.expired()&&live()==0,"terminal cleanup");
 std::cout<<"RESIDENT_FRAME_PASS uploads=2 bytes="<<data.size()+shorter.size()<<" reuse=1 variable_extent=1 stale_proof=1 native_hold=1 failed_upload=1 terminal_handles="<<live()<<"\n";return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}
