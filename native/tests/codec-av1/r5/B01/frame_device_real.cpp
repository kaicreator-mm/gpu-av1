#include "frame_dma_pool.hpp"
#include <chrono>
#include <fstream>
#include <iostream>
#include <thread>
#include <vector>
using namespace gav1::r5;
using namespace hetero;
unsigned checks=0;
void need(bool b,const char* msg){++checks;if(!b)throw std::runtime_error(msg);}
template<class F>void reject(F f){bool b=false;try{f();}catch(const std::exception&){b=true;}need(b,"expected rejection");}
CompletionProof wait(CompletionEvent& e){
    auto end=std::chrono::steady_clock::now()+std::chrono::seconds(10);
    while(std::chrono::steady_clock::now()<end){
        if(auto p=e.proof())return *p;
        if(e.poll()==EventStatus::failed)throw std::runtime_error("device operation failed");
        std::this_thread::yield();
    }throw std::runtime_error("timeout");
}
Credits one(){Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;return c;}
ResourceProfile profile(){ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=64*1024*1024;p.admitted[Resource::host_bytes]=32*1024*1024;p.admitted[Resource::pinned_bytes]=16*1024*1024;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=2;return p;}
void run(unsigned w,unsigned h,std::istream* input){
    constexpr unsigned frames=12;
    auto p=profile();FrameDmaPool pool(p,w,h,2,2,2);auto f=pool.layout();auto s=pool.stats();auto caps=pool.work_credits();
    need(caps[Resource::device_bytes]+s.device_bytes==p.admitted[Resource::device_bytes],"aggregate device");
    need(caps[Resource::host_bytes]+s.pinned_bytes==p.admitted[Resource::host_bytes]&&caps[Resource::pinned_bytes]+s.pinned_bytes==p.admitted[Resource::pinned_bytes],"aggregate pinned");
    CreditLedger ledger(caps);auto oversize=one();oversize[Resource::device_bytes]=caps[Resource::device_bytes]+1;
    need(!ledger.admit(oversize,ledger.operation(99999)),"persistent allocation cannot be double admitted");
    Id task=1;
    std::vector<uint8_t> raw(f.active_bytes),expected(f.active_bytes),out(f.active_bytes),next_raw(f.active_bytes);
    auto read=[&](unsigned n,std::vector<uint8_t>& raw){
        if(input){input->read(reinterpret_cast<char*>(raw.data()),raw.size());need(input->gcount()==std::streamsize(raw.size()),"real input extent");}
        else for(size_t i=0;i<raw.size();++i)raw[i]=uint8_t((i*17+i/31+n*23)%251);
    };
    auto upload=[&](unsigned gen,FrameKind k,const std::vector<uint8_t>& raw){
        auto op=ledger.operation(task++);auto v=std::make_shared<VersionLifetime>(DataVersion{41,k==FrameKind::original?1u:2u,gen},op);
        auto t=ledger.admit(one(),op);need(bool(t),"upload admission");
        auto e=pool.upload(op,v,k,raw);auto pr=wait(*e);v->publish(pr);ledger.complete(*t,pr);v->commit();return v;
    };
    auto retire=[&](auto& v,FrameKind k){v->seal();pool.retire(v,k);};
    // Only first reference is uploaded. Every later filtered version is
    // created and consumed in GPU memory; readback only at final boundary.
    read(1,raw);expected=raw;auto prior=upload(1,FrameKind::filtered,raw);
    read(2,raw);auto original=upload(2,FrameKind::original,raw);
    unsigned prefetched=0;
    for(unsigned gen=2;gen<=frames;++gen){
        auto op=ledger.operation(task++);auto next=std::make_shared<VersionLifetime>(DataVersion{41,2,gen},op);
        original->acquire(op);prior->acquire(op);auto t=ledger.admit(one(),op);need(bool(t),"kernel admission");
        reject([&]{pool.blend_witness(op,prior,original,next);});
        auto e=pool.blend_witness(op,original,prior,next);
        original->seal();prior->seal();
        reject([&]{pool.retire(prior,FrameKind::filtered);});reject([&]{pool.retire(original,FrameKind::original);});
        // Launch next original upload before polling the current kernel.
        // Two live admitted operations, separate lanes and frame slots.
        std::shared_ptr<VersionLifetime> pref;
        std::optional<Ticket> pt;
        std::unique_ptr<CompletionEvent> pe;
        if(gen<frames){
            read(gen+1,next_raw);auto pre=ledger.operation(task++);
            pref=std::make_shared<VersionLifetime>(DataVersion{41,1,gen+1},pre);
            pt=ledger.admit(one(),pre);need(bool(pt)&&ledger.live()==2,"concurrent prefetch admission");
            pe=pool.upload(pre,pref,FrameKind::original,next_raw);
            ++prefetched;
        }
        auto proof=wait(*e);
        next->publish(proof);next->commit();original->release(op,proof);prior->release(op,proof);ledger.complete(*t,proof);
        pool.retire(original,FrameKind::original);pool.retire(prior,FrameKind::filtered);
        for(size_t i=0;i<raw.size();++i)expected[i]=uint8_t((unsigned(raw[i])+expected[i]+1)/2);
        prior=std::move(next);
        if(pe){
            auto pp=wait(*pe);pref->publish(pp);pref->commit();ledger.complete(*pt,pp);
            original=std::move(pref);raw.swap(next_raw);
        }
        need(pool.stats().d2h==0,"no intermediate D2H");
    }
    auto op=ledger.operation(task++);prior->acquire(op);auto t=ledger.admit(one(),op);need(bool(t),"final read admission");
    auto e=pool.download(op,prior,FrameKind::filtered,out);auto pr=wait(*e);prior->release(op,pr);ledger.complete(*t,pr);retire(prior,FrameKind::filtered);
    need(out==expected,"device chain CPU oracle exact");
    s=pool.stats();need(s.uploads==frames&&s.downloads==1&&s.device_ops==frames-1&&s.recycles==2*frames-1&&prefetched==frames-2,"chain counts");
    need(s.h2d==frames*f.bytes&&s.d2h==f.bytes&&s.device_read_bytes==2*(frames-1)*f.bytes&&s.device_write_bytes==(frames-1)*f.bytes,"chain byte accounting");
    need(!ledger.live()&&ledger.used()==Credits{}&&pool.close(),"terminal");
    std::cout<<"FRAME_DEVICE "<<w<<"x"<<h<<" source="<<(input?"real":"synthetic")<<" frames="<<frames<<" device_ops="<<s.device_ops<<" h2d="<<s.h2d<<" d2h="<<s.d2h<<" device_read="<<s.device_read_bytes<<" device_write="<<s.device_write_bytes<<" retired="<<s.recycles<<" prefetch_submissions="<<prefetched<<" exact=1\n";
}
int main(int argc,char** argv){try{run(640,384,nullptr);run(1920,1080,nullptr);if(argc==2){std::ifstream f(argv[1],std::ios::binary);need(bool(f),"real source");run(608,1080,&f);}else need(argc==1,"usage");std::cout<<"B01_DEVICE checks="<<checks<<" PASS\n";}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
