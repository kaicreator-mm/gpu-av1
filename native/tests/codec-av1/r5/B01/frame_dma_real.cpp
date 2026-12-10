#include "frame_dma_pool.hpp"
#include <chrono>
#include <iostream>
#include <thread>
using namespace gav1::r5;
using namespace hetero;
unsigned checks=0;
void need(bool b,const char* msg){++checks;if(!b)throw std::runtime_error(msg);}
template<class F>void reject(F f){bool b=false;try{f();}catch(const std::exception&){b=true;}need(b,"expected rejection");}
CompletionProof wait(CompletionEvent& e){
    auto end=std::chrono::steady_clock::now()+std::chrono::seconds(10);
    while(std::chrono::steady_clock::now()<end){
        if(auto p=e.proof())return *p;
        if(e.poll()==EventStatus::failed)throw std::runtime_error("DMA failed");
        std::this_thread::yield();
    }
    throw std::runtime_error("DMA timeout");
}
Credits one(){Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;return c;}
ResourceProfile profile(){ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=64*1024*1024;p.admitted[Resource::host_bytes]=p.admitted[Resource::pinned_bytes]=16*1024*1024;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=2;return p;}
void run(unsigned w,unsigned h){
    auto p=profile();auto f=frame_storage420(w,h);
    auto bad=p;bad.admitted[Resource::pinned_bytes]=f.active_bytes*2;bad.admitted[Resource::host_bytes]=bad.admitted[Resource::pinned_bytes];
    if(f.bytes>f.active_bytes)reject([&]{FrameDmaPool x(bad,w,h,2,2,2);});
    FrameDmaPool pool(p,w,h,2,2,2);CreditLedger ledger(pool.work_credits());
    auto charge=pool.stats();need(charge.device_bytes==4*f.bytes&&charge.pinned_bytes==2*f.bytes,"actual allocated bytes");
    std::vector<uint8_t> src(f.active_bytes),ref(f.active_bytes),a(f.active_bytes),b(f.active_bytes);
    for(unsigned gen=1;gen<=6;++gen){
        for(size_t i=0;i<src.size();++i){src[i]=uint8_t(i*17+gen);ref[i]=uint8_t(i*19+gen*3);}
        auto po=ledger.operation(10*gen+1),pr=ledger.operation(10*gen+2);
        auto o=std::make_shared<ResidentFrame>(DataVersion{1,1,gen},po),r=std::make_shared<ResidentFrame>(DataVersion{1,2,gen},pr);
        auto to=ledger.admit(one(),po),tr=ledger.admit(one(),pr);need(to&&tr,"producer credits");
        reject([&]{pool.upload(pr,o,FrameKind::original,src);});
        auto eo=pool.upload(po,o,FrameKind::original,src),er=pool.upload(pr,r,FrameKind::filtered,ref);
        reject([&]{pool.retire(o,FrameKind::original);});
        auto oo=wait(*eo),rr=wait(*er);o->publish(oo);r->publish(rr);ledger.complete(*to,oo);ledger.complete(*tr,rr);
        auto ro=ledger.operation(10*gen+3),rf=ledger.operation(10*gen+4);
        auto ao=ledger.admit(one(),ro),ar=ledger.admit(one(),rf);need(ao&&ar,"reader credits");
        reject([&]{pool.download(ro,o,FrameKind::filtered,a);});
        auto d0=pool.download(ro,o,FrameKind::original,a),d1=pool.download(rf,r,FrameKind::filtered,b);
        o->seal();r->seal();o->commit();r->commit();
        reject([&]{pool.retire(o,FrameKind::original);});
        reject([&]{pool.retire(r,FrameKind::filtered);});
        auto pa=wait(*d0),pb=wait(*d1);
        need(a==src&&b==ref&&a!=b,"original and filtered exact independent bytes");
        o->release(ro,pa);r->release(rf,pb);ledger.complete(*ao,pa);ledger.complete(*ar,pb);
        pool.retire(o,FrameKind::original);pool.retire(r,FrameKind::filtered);
        reject([&]{pool.retire(o,FrameKind::original);});
        need(ledger.used()==Credits{}&&ledger.live()==0,"terminal work credits");
    }
    auto s=pool.stats();need(s.uploads==12&&s.downloads==12&&s.recycles==12&&s.h2d==12*f.bytes&&s.d2h==12*f.bytes,"actual DMA accounting");
    need(pool.close()&&pool.stats().destroyed&&!pool.stats().quarantined,"clean teardown");
    std::cout<<"FRAME_DMA "<<w<<"x"<<h<<" padded="<<f.bytes<<" device="<<s.device_bytes<<" pinned="<<s.pinned_bytes<<" h2d="<<s.h2d<<" d2h="<<s.d2h<<" uploads="<<s.uploads<<" downloads="<<s.downloads<<" retired="<<s.recycles<<" exact=1\n";
}
// Four live versions at once, with one generation retained while next
// generation is transferred. Same owner/ledger, independent frame banks.
void overlap(){
    auto p=profile();FrameDmaPool pool(p,1920,1080,2,2,2);CreditLedger ledger(pool.work_credits());
    auto f=pool.layout();std::vector<uint8_t> a(f.active_bytes),out(f.active_bytes);
    struct Live {std::shared_ptr<ResidentFrame> v;FrameKind kind;uint8_t value;};
    std::vector<Live> live;Id task=1;
    auto fill=[&](unsigned gen){
        auto po=ledger.operation(task++),pr=ledger.operation(task++);
        auto o=std::make_shared<ResidentFrame>(DataVersion{3,1,gen},po),r=std::make_shared<ResidentFrame>(DataVersion{3,2,gen},pr);
        auto to=ledger.admit(one(),po),tr=ledger.admit(one(),pr);need(to&&tr,"overlap producer credits");
        std::fill(a.begin(),a.end(),uint8_t(gen*10+1));auto eo=pool.upload(po,o,FrameKind::original,a);
        std::fill(a.begin(),a.end(),uint8_t(gen*10+2));auto er=pool.upload(pr,r,FrameKind::filtered,a);
        auto oo=wait(*eo),rr=wait(*er);o->publish(oo);r->publish(rr);ledger.complete(*to,oo);ledger.complete(*tr,rr);
        live.push_back({o,FrameKind::original,uint8_t(gen*10+1)});live.push_back({r,FrameKind::filtered,uint8_t(gen*10+2)});
    };
    fill(1);fill(2);
    auto rejected=ledger.operation(task++);auto v=std::make_shared<ResidentFrame>(DataVersion{3,1,3},rejected);
    auto ticket=ledger.admit(one(),rejected);need(bool(ticket),"backpressure admission");
    reject([&]{pool.upload(rejected,v,FrameKind::original,a);});
    auto read_retire=[&](Live& x){
        auto op=ledger.operation(task++);auto t=ledger.admit(one(),op);need(bool(t),"overlap read credits");
        auto e=pool.download(op,x.v,x.kind,out);x.v->seal();x.v->commit();reject([&]{pool.retire(x.v,x.kind);});
        auto proof=wait(*e);need(std::all_of(out.begin(),out.end(),[&](uint8_t b){return b==x.value;}),"retained generation exact");
        x.v->release(op,proof);ledger.complete(*t,proof);pool.retire(x.v,x.kind);
    };
    read_retire(live[0]);read_retire(live[1]);
    // The same admitted operation can retry after a pre-launch capacity
    // rejection, since no event or physical access was bound.
    std::fill(a.begin(),a.end(),31);auto e=pool.upload(rejected,v,FrameKind::original,a);auto proof=wait(*e);v->publish(proof);ledger.complete(*ticket,proof);
    live.push_back({v,FrameKind::original,31});
    // Generation 2 must survive the generation 3 reuse of bank 1.
    for(size_t i=2;i<live.size();++i)read_retire(live[i]);
    auto s=pool.stats();need(s.uploads==5&&s.downloads==5&&s.recycles==5,"overlap accounting");
    need(ledger.used()==Credits{}&&pool.close(),"overlap teardown");
    std::cout<<"FRAME_DMA_OVERLAP live=4 generations=3 recycled=5 backpressure=1 exact=1\n";
}
void cancelled(){
    auto p=profile();FrameDmaPool pool(p,640,384,2,2,2);CreditLedger ledger(pool.work_credits());
    auto op=ledger.operation(1);auto v=std::make_shared<ResidentFrame>(DataVersion{2,1,1},op);
    auto t=ledger.admit(one(),op);need(bool(t),"cancel admission");std::vector<uint8_t> a(pool.layout().active_bytes,7);
    auto e=pool.upload(op,v,FrameKind::original,a);
    need(e->quiesce(),"cancel quiescent");need(e->poll()==EventStatus::failed&&!e->proof()&&!v->available(),"cancel no publication");
    ledger.quarantine(*t);need(pool.stats().terminal&&pool.stats().destroyed,"cancel terminal");
    reject([&]{pool.upload(op,v,FrameKind::original,a);});
}
void wrong_reader(){
    FrameDmaPool pool(profile(),640,384,2,2,2);CreditLedger ledger(pool.work_credits());
    auto p=ledger.operation(1);auto v=std::make_shared<ResidentFrame>(DataVersion{5,1,1},p);
    auto t=ledger.admit(one(),p);need(bool(t),"producer admit");std::vector<uint8_t> raw(pool.layout().active_bytes,7),out(raw.size(),99);
    auto e=pool.upload(p,v,FrameKind::original,raw);auto pp=wait(*e);v->publish(pp);v->commit();ledger.complete(*t,pp);
    auto reader=ledger.operation(2);
    // Acquiring the reader then failing event admission must quarantine the
    // entire pool rather than leave an orphaned reader or recyclable slot.
    reject([&]{pool.download(reader,v,FrameKind::original,out);});
    need(pool.stats().terminal&&pool.stats().destroyed&&!v->available()&&!v->can_retire(),"bad reader terminal");
    need(std::all_of(out.begin(),out.end(),[](uint8_t x){return x==99;}),"no failed read publication");
    reject([&]{pool.retire(v,FrameKind::original);});need(ledger.live()==0,"no fabricated reader admission");
}
void regions(){
    FrameDmaPool pool(profile(),1920,1080,2,2,2);CreditLedger ledger(pool.work_credits());auto f=pool.layout();
    std::vector<uint8_t> src(f.active_bytes);for(size_t i=0;i<src.size();++i)src[i]=uint8_t((i*17+i/53)%251);
    auto op=ledger.operation(1);auto v=std::make_shared<ResidentFrame>(DataVersion{6,1,1},op);
    auto t=ledger.admit(one(),op);need(bool(t),"region producer admit");auto e=pool.upload(op,v,FrameKind::original,src);
    auto proof=wait(*e);v->publish(proof);v->commit();ledger.complete(*t,proof);
    uint64_t transferred=0,active=0;Id task=2;size_t base=0;
    for(unsigned p=0;p<3;++p){auto plane=f.planes[p];
        for(auto rect:std::array<std::array<uint64_t,4>,3>{{{0,0,16,16},{plane.width-32,plane.rows-32,32,32},{plane.width/2,plane.rows/2,64,64}}}){
            auto [x,y,w,h]=rect;auto r=region_read(f,p,x,y,w,h);std::vector<uint8_t> out(r.active_bytes,99),expected;
            for(uint64_t j=0;j<h;++j){auto at=base+(y+j)*plane.width+x;expected.insert(expected.end(),src.begin()+at,src.begin()+at+w);}
            auto reader=ledger.operation(task++);auto rt=ledger.admit(one(),reader);need(bool(rt),"region reader admit");
            reject([&]{pool.download_region(reader,v,FrameKind::original,p,plane.width,y,w,h,out);});
            auto read=pool.download_region(reader,v,FrameKind::original,p,x,y,w,h,out);
            reject([&]{pool.retire(v,FrameKind::original);});auto rp=wait(*read);
            need(out==expected,"region exact crop");v->release(reader,rp);ledger.complete(*rt,rp);
            transferred+=r.transfer_bytes;active+=r.active_bytes;
        }base+=plane.width*plane.rows;
    }
    v->seal();pool.retire(v,FrameKind::original);
    auto stats=pool.stats();need(stats.region_downloads==9&&stats.downloads==0&&stats.region_d2h==transferred&&stats.d2h==transferred&&stats.region_active_bytes==active,"region exact byte accounting");
    need(transferred<9*f.bytes&&ledger.live()==0&&pool.close(),"region terminal");
    std::cout<<"FRAME_REGION count=9 transfer="<<transferred<<" active="<<active<<" full_frame_equivalent="<<9*f.bytes<<" exact=1\n";
}
int main(){try{run(640,384);run(1920,1080);overlap();cancelled();wrong_reader();regions();std::cout<<"B01_FRAME_DMA checks="<<checks<<" PASS\n";}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
