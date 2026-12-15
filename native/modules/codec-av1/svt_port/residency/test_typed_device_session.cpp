#include "typed_device_session.hpp"
#include <iostream>
using namespace r9svt;using namespace hetero;
static void need(bool v,const char*m){if(!v)throw std::logic_error(m);}
template<class F>void reject(F f){bool caught=false;try{f();}catch(const std::exception&){caught=true;}need(caught,"expected rejection");}
int main(){try{
 CudaDriver d;auto live=reinterpret_cast<int(*)()>(dlsym(d.lib,"r9_fake_live"));auto reset=reinterpret_cast<void(*)(int)>(dlsym(d.lib,"r9_fake_reset"));
 need(live&&reset,"isolated test DSO required");reset(0);
 std::array<LaneRequest,3> req{{{LaneKind::hme,8},{LaneKind::fullpel,8},{LaneKind::coeff,8}}};
 std::array<uint64_t,2> frames{8192,8192};
 const char image[]="test PTX";std::array<ModuleSpec,4> mods{{{{image,sizeof(image)},{"r9_me_small","r9_me_large"}},{{image,sizeof(image)},{"r9_fullpel"}},{{image,sizeof(image)},{"r9_rdoq_batch"}},{{image,sizeof(image)},{"r9_fused_coeff"}}}};
 uint64_t lane_bytes=0,control=4096;for(auto r:req){auto p=plan_lane(r);lane_bytes+=p.bytes;control+=p.control;}
 ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=lane_bytes+16384;p.admitted[Resource::pinned_bytes]=lane_bytes;p.admitted[Resource::host_bytes]=lane_bytes+control;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=3;
 auto open=[&](ResourceProfile q,std::span<const ModuleSpec> m){return TypedDeviceSession::open(d,42,q,req,frames,4096,0,m);};
 auto low=p;--low.admitted[Resource::host_bytes];reject([&]{open(low,mods);});need(live()==0,"host budget allocated");
 low=p;--low.admitted[Resource::device_bytes];reject([&]{open(low,mods);});need(live()==0,"device budget allocated");
 low=p;--low.admitted[Resource::pinned_bytes];reject([&]{open(low,mods);});need(live()==0,"pinned budget allocated");
 reject([&]{open(p,std::span(mods).first(3));});need(live()==0,"missing function allocated");
 auto s=open(p,mods);need(live()==17,"session handle count");
 auto h=s->hme(0);auto f=s->fullpel(1);auto c=s->coeff(2);
 need(h->idle()&&f->idle()&&c->idle(),"real providers idle");
 reject([&]{s->hme(0);});reject([&]{s->fullpel(0);});need(!s->close(),"live providers close");
 auto src=s->acquire_frame(0,1,8192),ref=s->acquire_frame(1,1,8192);need(live()==19,"frames");
 FrameBinding sb{42,7,1,1,7,8192},rb{42,8,1,1,8,8192};
 r9me::Search j{0,0,64,64,64,4,4,4,4,0,0,0};bool consumed=false;
 auto w=h->prepare(1,{sb,src},{rb,ref},std::span(&j,1),HmeRoute::small_gpu,[&](auto){consumed=true;});
 // Real provider, R8 operation and completion; fake driver rejects upload.
 CreditLedger ledger(p.admitted);auto op=ledger.operation(1);auto ticket=ledger.admit(w.work,op);need(bool(ticket),"ledger admit");
 auto event=w.launch(op);need(event->poll()==EventStatus::failed&&!event->proof()&&event->quiesce()&&!consumed&&h->failed(),"failed upload proof");
 ledger.quarantine(*ticket);event.reset();h.reset();need(!s->close(true),"callback retains provider");w={};
 f.reset();c.reset();reject([&]{s->hme(0);});need(!s->close(),"poisoned lane close");
 need(s->close(true)&&live()==0,"abort cleanup");
 auto stats=s->backing_stats();need(stats.allocated_device==0&&stats.allocated_pinned==0,"backing residual");
 std::cout<<"TYPED_SESSION_PASS providers=3 lane_bytes="<<lane_bytes<<" control="<<control<<" device_reserved="<<stats.reserved_device<<" pinned_reserved="<<stats.reserved_pinned<<" failed_upload_no_proof=1 terminal_handles="<<live()<<"\n";return 0;
 }catch(const std::exception&e){std::cerr<<e.what()<<'\n';return 1;}}
