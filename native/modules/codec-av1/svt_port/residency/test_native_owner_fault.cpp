// Exercise the real native bridge owner and its queue in an isolated process.
// Include implementation only in this test TU to observe queue admission
// under its existing mutex; no production test control or exposed ABI.
#include "../me/live/me_native_device.cpp"
#include <atomic>
#include <numeric>
#include <iostream>
static void check(bool v,const char*m){if(!v){std::cerr<<m<<'\n';std::abort();}}
template<class F>void until(F f,const char*m){
 auto deadline=std::chrono::steady_clock::now()+std::chrono::seconds(5);
 while(!f()){check(std::chrono::steady_clock::now()<deadline,m);std::this_thread::yield();}
}
int main(int argc,char**argv){
 check(argc==2&&(std::string(argv[1])=="0"||std::string(argv[1])=="1"||std::string(argv[1])=="2"),"mode");
 unsetenv("R9_ME_DEVICE_PHYSICAL_LIMIT");unsetenv("R9_ME_FULLPEL_LIMIT");
 setenv("R9_ME_DEVICE_TEST_LIMIT","16",1);setenv("R9_RDOQ_DEVICE_LIMIT","32",1);
 setenv("R9_FUSED_LIVE","1",1);setenv("R9_RESIDUAL_LIVE","1",1);setenv("R9_RESIDUAL_CTA",argv[1],1);
 CudaDriver api;
 auto arm=reinterpret_cast<void(*)(int)>(dlsym(api.lib,"r9_fake_owner_gate_set"));
 auto gate=reinterpret_cast<int(*)()>(dlsym(api.lib,"r9_fake_owner_gate_get"));
 auto live=reinterpret_cast<int(*)()>(dlsym(api.lib,"r9_fake_live"));
 check(arm&&gate&&live,"isolated driver only");
 auto&s=service();check(s.ready&&!s.failed,"owner ready");
 constexpr unsigned owners=7,n=256;
 struct Slot{std::array<int32_t,n>c,q,d;R9FuseOutV1 out;std::atomic<int>rc{99};};
 std::array<Slot,owners>slots;std::array<int16_t,n>res{},scan{};std::iota(scan.begin(),scan.end(),int16_t(0));
 FuseJob fj{};fj.txb.n=n;fj.txb.tx_size=2;fj.txb.shift=av1_get_tx_scale_tab[2];fj.txb.sq_size=16;fj.fp=1;fj.tx_pixels=n;fj.eob_th=0;fj.eob_fast_th=100;fj.update_context=1;
 QuantParams qp{};qp.dequant[0]=qp.dequant[1]=64;auto j=std::bit_cast<R9FuseJobV1>(fj);auto p=std::bit_cast<R9QuantV1>(qp);
 LvMapCoeffCost rate{};LvMapEobCost ec{};
 constexpr int sentinel=1234567;const R9FuseOutV1 untouched{7,7,7,7,7};
 for(auto&x:slots){x.c.fill(sentinel);x.q.fill(sentinel);x.d.fill(sentinel);x.out=untouched;}
 auto call=[&](unsigned i){auto&x=slots[i];x.rc.store(r9_residual_device_v1(&j,&p,res.data(),16,16,0,x.c.data(),x.q.data(),x.d.data(),scan.data(),&rate,sizeof(rate),&ec,sizeof(ec),&x.out));};
 arm(1);std::vector<std::thread>threads;threads.emplace_back(call,0);
 until([&]{return gate()==2;},"active query gate");
 for(unsigned i=1;i<owners;++i)threads.emplace_back(call,i);
 until([&]{std::lock_guard l(s.mu);return s.rd_active&&s.rd_count==owners-1;},"pending owners");
 // ME arrives while the active coefficient wave is blocked. It must not
 // be admitted to the failed frontier or dereference its borrowed arena.
 std::array<uint8_t,4096>src{},ref{};
 R9HmeArenaGroupV1 g{{src.data(),src.size(),1,1,64,64,64,1,8,0},{ref.data(),ref.size(),2,2,64,64,64,1,8,0},1,0,0,0,0};
 R9HmeV1 h{src.data(),ref.data(),64,64,64,8,8,4,4,0,0,0};R9HmeOutV1 mo{123,456,789};int32_t status=77;std::atomic<int>me_rc{99},end_rc{99};
 threads.emplace_back([&]{me_rc=r9_me_hme_device_scoped_v1(1,&g,&h,1,&mo,&status);});
 until([&]{std::lock_guard l(s.mu);return s.current!=nullptr;},"pending ME");
 threads.emplace_back([&]{end_rc=r9_me_device_end_scope_v1(1);});
 until([&]{std::lock_guard l(s.mu);return s.ending==1;},"retirement waiter");
 auto all_blocked=[&]{for(auto&x:slots)check(x.rc==99,"early owner return");check(me_rc==99&&end_rc==99,"early ME/retirement");};
 all_blocked();arm(3);until([&]{return gate()==4;},"drain gate");all_blocked();arm(5);
 for(auto&t:threads)t.join();
 s.worker.join();
 for(auto&x:slots){check(x.rc==-1,"coefficient failure return");check(std::all_of(x.c.begin(),x.c.end(),[](int v){return v==sentinel;})&&std::all_of(x.q.begin(),x.q.end(),[](int v){return v==sentinel;})&&std::all_of(x.d.begin(),x.d.end(),[](int v){return v==sentinel;})&&!memcmp(&x.out,&untouched,sizeof(untouched)),"failed output written");}
 check(me_rc==-1&&end_rc==-1&&mo.sad==123&&mo.x==456&&mo.y==789&&status==77,"ME/retirement failure");
 call(0);check(slots[0].rc==-1&&r9_me_device_end_scope_v1(1)==-1,"failed latch");
 check(s.failed&&!s.current&&!s.rd_count&&!s.rd_active&&!s.ending&&s.terminal==0&&live()==0,"terminal state");
 std::cout<<"NATIVE_OWNER_FAULT_PASS mode="<<argv[1]<<" active=1 queued="<<owners-1<<" me=1 retirement=1 blocked_until_drain=1 late_rejected=1 terminal_handles="<<live()<<'\n';
}
