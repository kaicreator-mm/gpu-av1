#include "resident_provider.hpp"
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <array>
#include <cstring>
#include <chrono>
#include <sched.h>
#include <thread>
#include <map>
using namespace gav1;
using Bytes=std::vector<uint8_t>;
void need(bool v,const char* s){if(!v)throw std::runtime_error(s);}
Bytes read(const char* f){std::ifstream s(f,std::ios::binary);need(bool(s),"input file");return {std::istreambuf_iterator<char>(s),{}};}
bool equal(const gav1_score_result& a,const gav1_score_result& b){return a.error==b.error&&a.pixels==b.pixels&&a.sse==b.sse&&!std::memcmp(a.recon,b.recon,a.pixels);}
struct Group {Bytes src,pred;gav1_score_group g{};};
int main(int argc,char** argv){
    try{
        need(argc==6,"usage: cuda_neutral_real cubin native.so source4.yuv ref.yuv selected.bin");
        auto raw=read(argv[3]),ref=read(argv[4]);constexpr size_t frame=3110400;
        need(raw.size()==4*frame&&ref.size()==frame,"fixture shape");
        auto source=std::span(raw).subspan(frame,frame);
        std::array<Group,64> groups;std::array<gav1_score_group,64> desc;std::array<ResidentGroup,64> rd;
        for(unsigned i=0;i<groups.size();i++){
            auto& x=groups[i];auto& d=rd[i];unsigned p=i%3,n=i%4==0?16:i%4==1?64:32;
            unsigned pw=p?960:1920,ph=p?540:1080;
            unsigned bx=(i*3)%(pw/n),by=(i*5)%(ph/n),rx=(bx+1)%(pw/n),ry=(by+2)%(ph/n);
            d.plane=p;d.src_x=bx*n;d.src_y=by*n;d.ref_x=rx*n;d.ref_y=ry*n;d.count=2;d.qindex=208;
            size_t off=p==0?0:p==1?2073600:2592000;
            for(unsigned row=0;row<n;row++){
                size_t k=off+(by*n+row)*pw+bx*n,j=off+(ry*n+row)*pw+rx*n;
                x.src.insert(x.src.end(),source.begin()+k,source.begin()+k+n);
                x.pred.insert(x.pred.end(),ref.begin()+j,ref.begin()+j+n);
            }
            x.g.count=2;x.g.qindex=208;x.g.source=x.src.data();x.g.prediction=x.pred.data();x.g.pixels=n*n;
            for(unsigned j=0;j<2;j++){auto& c=x.g.coeff[j];c.tx_size=n;c.eob=4;c.scan[0]=int(i%5)-2;c.scan[1]=j?2:-1;c.scan[3]=p+1;d.coeff[j]=c;}
            desc[i]=x.g;
        }
        std::vector<gav1_score_result> oracle;std::array<uint32_t,64> choice{};
        {
            cpu_set_t mask;CPU_ZERO(&mask);need(sched_getaffinity(0,sizeof mask,&mask)==0,"affinity");int cpu=-1;
            for(int i=0;i<CPU_SETSIZE;i++)if(CPU_ISSET(i,&mask)){cpu=i;break;}
            gav1_score_pool* pool=nullptr;need(cpu>=0&&gav1_score_create(argv[2],&cpu,1,&pool)==GAV1_OK,"CPU oracle");
            std::unique_ptr<gav1_score_pool,decltype(&gav1_score_destroy)> owner(pool,gav1_score_destroy);
            for(size_t i=0;i<desc.size();i++){
                uint64_t t=0;std::array<gav1_score_result,2> r{};
                need(gav1_score_submit(pool,&desc[i],1,&t)==GAV1_OK&&gav1_score_consume(pool,t,0,r.data(),2)==GAV1_OK,"CPU score");
                need(!r[0].error&&!r[1].error,"CPU arithmetic");choice[i]=r[1].sse<r[0].sse?1:0;
                oracle.insert(oracle.end(),r.begin(),r.end());
            }
        }


        using namespace hetero;
        auto reject=[](auto f){try{f();return false;}catch(const std::exception&){return true;}};
        ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;
        auto& cap=p.admitted;
        cap[Resource::host_bytes]=4*1024*1024;cap[Resource::pinned_bytes]=512*1024;
        cap[Resource::device_bytes]=12*1024*1024;cap[Resource::scratch_bytes]=4*1024*1024;
        cap[Resource::task_slots]=4;cap[Resource::event_slots]=2;
        DataVersion source_id{1,1,1},ref_id{1,2,1};
        auto denied=p;denied.gpu_admitted=false;
        need(reject([&]{ResidentProvider x(argv[1],denied,source_id,ref_id,1920,1080,source,ref,2,16);}),"GPU authority denial");
        auto no_release=p;no_release.admitted[Resource::task_slots]=1;
        need(reject([&]{ResidentProvider x(argv[1],no_release,source_id,ref_id,1920,1080,source,ref,2,16);}),"release authority denial");
        ResidentProvider provider(argv[1],p,source_id,ref_id,1920,1080,source,ref,2,16);
        auto initial=provider.stats();need(initial.admitted_slots==2&&initial.admitted_groups==15,"actual layout");
        Credits work{},keep{},release{},pool{};
        work[Resource::host_bytes]=cap[Resource::host_bytes]/2;
        work[Resource::pinned_bytes]=initial.pinned_bytes/2;
        work[Resource::device_bytes]=(initial.device_bytes-2*frame+initial.scratch_bound)/2;
        work[Resource::scratch_bytes]=initial.scratch_bound/2;
        work[Resource::task_slots]=2;work[Resource::event_slots]=1;
        keep=work;keep[Resource::task_slots]=1;keep[Resource::event_slots]=0;
        release[Resource::task_slots]=release[Resource::event_slots]=1;
        for(size_t k=0;k<pool.v.size();k++)pool.v[k]=2*work.v[k];
        need(pool[Resource::device_bytes]+2*frame<=cap[Resource::device_bytes],"pool plus fixed pair bound");
        CreditLedger ledger(pool);
        auto submit=[&](const Operation& op,Id impl){return provider.submit({impl,op,provider.staged_accesses(),{}});};
        auto bad=ledger.operation(999);
        auto bad_score=provider.stage_score(bad,{1,999,1},std::span(rd).first(1));
        need(reject([&]{bad_score->summaries();}),"no early score");
        need(reject([&]{submit(bad,ResidentProvider::score_id);})&&provider.stats().batches==0,"unadmitted operation no launch");
        struct Active {
            unsigned index,start,count;
            Operation op;
            std::unique_ptr<VersionLifetime> version;
            Ticket ticket;
            std::shared_ptr<const ResidentProvider::Score> score;
            std::unique_ptr<CompletionEvent> event;
            std::optional<Operation> gather_op;
            std::shared_ptr<const ResidentProvider::Gather> gather;
        };
        constexpr unsigned rounds=8;
        unsigned per=(64+initial.admitted_groups-1)/initial.admitted_groups,total=per*rounds;
        unsigned next=0,done=0,pressure=0,proofs=0;uint64_t candidates=0,selected=0;
        bool wrong_access=false,early_gather=false,foreign_proof=false,close_live=false;
        std::vector<Active> live;std::map<unsigned,Bytes> outputs;
        auto started=std::chrono::steady_clock::now();
        while(done<total){
            bool progress=false;
            while(next<total){
                auto op=ledger.operation(2*next+1);
                auto v=std::make_unique<VersionLifetime>(DataVersion{1,100+next,1},op);
                auto ticket=ledger.admit_retained(work,keep,release,*v);
                if(!ticket){++pressure;break;}
                unsigned start=(next%per)*initial.admitted_groups,count=std::min(initial.admitted_groups,64-start);
                auto score=provider.stage_score(op,v->id(),std::span(rd).subspan(start,count));
                if(!wrong_access){
                    auto acc=provider.staged_accesses();std::vector<DataAccess> changed(acc.begin(),acc.end());
                    changed.back().bytes++;
                    need(reject([&]{provider.submit({ResidentProvider::score_id,op,changed,{}});}),"wrong descriptor");
                    wrong_access=true;
                }
                auto event=submit(op,ResidentProvider::score_id);
                if(!early_gather){
                    auto g=ledger.operation(5000);
                    std::vector<uint32_t> c(count,0);
                    need(reject([&]{provider.stage_gather(g,v->id(),{1,8000,1},c);}),"unpublished gather");
                    early_gather=true;
                }
                if(!close_live){need(reject([&]{provider.close();}),"live close");close_live=true;}
                live.push_back({next,start,count,op,std::move(v),*ticket,score,std::move(event),{},{}});
                ++next;candidates+=2*count;progress=true;
            }
            for(auto it=live.begin();it!=live.end();){
                auto& a=*it;
                auto proof=a.event->proof();
                if(!proof){
                    need(a.event->poll()!=EventStatus::failed,"physical completion failed");
                    ++it;continue;
                }
                if(!a.gather_op){
                    need(proof->matches(a.op),"score operation proof");
                    if(!foreign_proof&&live.size()==2){
                        auto& other=(&a==&live[0])?live[1]:live[0];
                        need(reject([&]{ledger.complete(other.ticket,*proof);}),"foreign proof denied");
                        foreign_proof=true;
                    }
                    a.version->publish(*proof);ledger.complete(a.ticket,*proof);++proofs;
                    auto s=a.score->summaries();need(s.size()==2*a.count,"summary count");
                    std::vector<uint32_t> choices;
                    for(unsigned i=0;i<a.count;i++){
                        auto base=a.start+i;
                        for(unsigned j=0;j<2;j++){
                            auto x=s[2*i+j];auto& y=oracle[2*base+j];
                            need(x.error==y.error&&x.pixels==y.pixels&&x.sse==y.sse,"score oracle");
                        }
                        choices.push_back(choice[base]);
                    }
                    auto g=ledger.operation(2*a.index+2);
                    a.version->acquire(g);a.version->seal();a.version->commit();
                    need(!a.version->can_retire(),"reader still live");
                    ledger.begin_release(a.ticket,*a.version,g);
                    a.gather=provider.stage_gather(g,a.version->id(),{1,10000+a.index,1},choices);
                    a.event=submit(g,ResidentProvider::gather_id);a.gather_op=g;progress=true;++it;continue;
                }
                need(proof->matches(*a.gather_op),"gather operation proof");
                auto r=a.gather->results();need(r.size()==a.count,"gather count");
                Bytes bytes;
                for(unsigned i=0;i<a.count;i++){
                    auto base=a.start+i;
                    need(equal(r[i],oracle[2*base+choice[base]]),"gather oracle");
                    bytes.insert(bytes.end(),r[i].recon,r[i].recon+r[i].pixels);
                }
                need(reject([&]{ledger.finish_release(a.ticket,*proof,*a.version);}),"early release denied");
                a.version->release(*a.gather_op,*proof);ledger.finish_release(a.ticket,*proof,*a.version);
                need(!a.version->available(),"version retired");++proofs;
                need(outputs.emplace(a.index,std::move(bytes)).second,"gather ordering");
                selected+=a.count;++done;it=live.erase(it);progress=true;
            }
            need(std::chrono::steady_clock::now()-started<std::chrono::seconds(40),"neutral progress timeout");
            if(!progress)std::this_thread::yield();
        }
        need(next==total&&live.empty()&&ledger.live()==0&&ledger.used()==Credits{}&&pressure&&foreign_proof,"final neutral ledger");
        Bytes canonical,got,want;
        for(unsigned i=0;i<64;i++){auto& r=oracle[2*i+choice[i]];canonical.insert(canonical.end(),r.recon,r.recon+r.pixels);}
        for(auto& [i,b]:outputs){(void)i;got.insert(got.end(),b.begin(),b.end());}
        for(unsigned i=0;i<rounds;i++)want.insert(want.end(),canonical.begin(),canonical.end());
        need(got==want&&candidates==1024&&selected==512&&proofs==2*total,"same actual work");
        provider.close();auto stats=provider.stats();
        need(stats.context_destroyed&&!stats.cleanup_errors&&stats.peak_reserved==2,"normal teardown");
        // Actual cancellation of a launched CUDA operation. A successful
        // quiesce never creates a successful operation proof.
        ResidentProvider failed(argv[1],p,source_id,ref_id,1920,1080,source,ref,2,16);
        CreditLedger quarantine(pool);
        auto op=quarantine.operation(1);VersionLifetime v({2,100,1},op);
        auto ticket=quarantine.admit_retained(work,keep,release,v);need(bool(ticket),"cancel admission");
        auto result=failed.stage_score(op,v.id(),std::span(rd).first(15));
        auto event=failed.submit({ResidentProvider::score_id,op,failed.staged_accesses(),{}});
        need(failed.stats().batches==1,"actual launch before cancellation");
        need(event->quiesce()&&event->poll()==EventStatus::failed&&!event->proof(),"quiescence without proof");
        quarantine.quarantine(*ticket);
        need(quarantine.live()==1&&quarantine.used()==work&&!v.available(),"quarantined credits");
        need(reject([&]{result->summaries();})&&reject([&]{failed.stage_score(op,{2,101,1},std::span(rd).first(1));}),"terminal provider");
        auto fs=failed.stats();need(fs.context_destroyed&&!fs.cleanup_errors&&fs.poisoned,"cancel teardown");
        std::ofstream f(argv[5],std::ios::binary);f.write(reinterpret_cast<const char*>(canonical.data()),canonical.size());need(bool(f),"selected output");
        std::cout<<"{\"slots\":2,\"groups\":15,\"candidates\":"<<candidates<<",\"selected\":"<<selected
            <<",\"proofs\":"<<proofs<<",\"retired_versions\":"<<done<<",\"pressure\":"<<pressure
            <<",\"terminal_credits_zero\":true,\"foreign_proof_rejected\":true,\"early_release_rejected\":true,"
            <<"\"wrong_descriptor_rejected\":true,\"unadmitted_launch_rejected\":true,\"cancel_quiesced\":true,"
            <<"\"cancel_proof_denied\":true,\"cancel_credits_quarantined\":true,\"exact\":true,\"h2d\":"<<stats.h2d
            <<",\"d2h\":"<<stats.d2h<<",\"device_bytes\":"<<stats.device_bytes<<",\"pinned_bytes\":"<<stats.pinned_bytes
            <<",\"scratch_bound\":"<<stats.scratch_bound<<"}\n";
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
