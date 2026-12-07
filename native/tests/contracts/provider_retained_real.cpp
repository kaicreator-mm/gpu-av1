// Actual AV1 numeric consumer witness. The neutral library itself has no
// codec dependency; only this test adapter imports the existing C ABI.
#include "hetero/contracts.hpp"
#include "hetero/host_profile.hpp"
#include "gav1/score.h"
#include <algorithm>
#include <chrono>
#include <cstring>
#include <fstream>
#include <future>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <thread>
using namespace hetero;
using Bytes=std::vector<uint8_t>;
using Clock=std::chrono::steady_clock;
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
Bytes read(const char* f){std::ifstream s(f,std::ios::binary);need(bool(s),"input");return {std::istreambuf_iterator<char>(s),{}};}
struct Group {Bytes src,pred;gav1_score_group g{};};
struct Command {uint32_t slot,group,chosen;};
class HostEvent final:public CompletionEvent {
    std::future<void> future_;
    EventStatus state_=EventStatus::pending;
    void consume(){try{future_.get();state_=EventStatus::complete;}catch(...){state_=EventStatus::failed;}}
public:
    explicit HostEvent(const Operation& task,std::future<void> f):CompletionEvent(task),future_(std::move(f)){}
    EventStatus poll()override{
        if(state_==EventStatus::pending&&future_.wait_for(std::chrono::seconds(0))==std::future_status::ready)consume();
        return state_;
    }
    bool quiesce()noexcept override{
        try{if(state_==EventStatus::pending){future_.wait();consume();}return true;}catch(...){return false;}
    }
    ~HostEvent()override{quiesce();}
};
struct Slot {
    std::array<gav1_score_result,2> result{};
    gav1_score_result gathered{};
    bool retained{},selected{};
};
class HostAdapter final:public Provider {
    std::unique_ptr<gav1_score_pool,decltype(&gav1_score_destroy)> pool_{nullptr,gav1_score_destroy};
    const std::vector<Group>& groups_;
public:
    std::array<Slot,2> slots{};
    uint64_t score_calls{},gather_calls{};
    HostAdapter(const char* alg,int cpu,const std::vector<Group>& g):groups_(g){
        gav1_score_pool* p=nullptr;need(gav1_score_create(alg,&cpu,1,&p)==GAV1_OK,"actual score provider");pool_.reset(p);
    }
    // This scoped owner waits for each event before submitting another;
    // retained result memory remains live across events.
    std::unique_ptr<CompletionEvent> submit(const Submission& s)override{
        need(s.operation.task()&&s.payload.size()==sizeof(Command)&&s.accesses.size()==1,"neutral submission");
        Command c{};std::memcpy(&c,s.payload.data(),sizeof c);
        need(c.slot<slots.size()&&c.group<groups_.size(),"command identity");
        const auto v=DataVersion{1,Id(c.group)+1,1};
        need(s.accesses[0].data==v&&s.accesses[0].offset==0&&s.accesses[0].bytes==2*sizeof(gav1_score_result),"version/range");
        auto& slot=slots[c.slot];
        if(s.implementation==1){
            need(s.accesses[0].write&&!slot.retained,"live slot overwrite");
            return std::make_unique<HostEvent>(s.operation,std::async(std::launch::async,[this,c]{
                auto& r=slots[c.slot];uint64_t t=0;
                need(gav1_score_submit(pool_.get(),&groups_[c.group].g,1,&t)==GAV1_OK,"actual score submit");
                need(gav1_score_consume(pool_.get(),t,0,r.result.data(),2)==GAV1_OK,"actual score consume");
                need(!r.result[0].error&&!r.result[1].error,"arithmetic result");
                r.retained=true;r.selected=false;++score_calls;
            }));
        }
        need(s.implementation==2&&!s.accesses[0].write&&slot.retained&&!slot.selected&&c.chosen<2,"invalid gather");
        return std::make_unique<HostEvent>(s.operation,std::async(std::launch::async,[this,c]{
            auto& r=slots[c.slot];r.gathered=r.result[c.chosen];r.selected=true;++gather_calls;
        }));
    }
};
CompletionProof complete(Provider& p,Id impl,const Operation& op,Command cmd,DataVersion version,bool write){
    auto task=op.task();
    DataAccess a{version,0,2*sizeof(gav1_score_result),write};
    Dependency dep{task>2?task-2:task+2,DependencyKind::published};
    SemanticTask semantic{task,impl,1,task,write?std::span<const Dependency>{}:std::span<const Dependency>(&dep,1),std::span(&a,1),1};
    Credits cost{};cost[Resource::host_bytes]=(write?2:1)*sizeof(gav1_score_result);
    cost[Resource::task_slots]=cost[Resource::event_slots]=1;
    Capability capability{impl,impl,1,1,DeviceKind::cpu,1,2,false,true,false,cost};
    need(eligible(semantic,capability,cost)&&!eligible(semantic,capability,Credits{}),"actual task capability");
    Submission s{impl,op,std::span(&a,1),std::as_bytes(std::span(&cmd,1))};
    auto e=p.submit(s);need(bool(e),"event");
    const auto end=Clock::now()+std::chrono::seconds(5);
    for(;;){
        auto status=e->poll();
        if(status==EventStatus::complete){auto proof=e->proof();need(proof&&proof->matches(op)&&e->quiesce(),"quiescence and identity");return *proof;}
        need(status==EventStatus::pending&&Clock::now()<end,"event failure or timeout");
        std::this_thread::yield();
    }
}
Credits budget(uint64_t bytes,uint64_t slots){
    Credits c;c[Resource::host_bytes]=bytes;c[Resource::task_slots]=slots;c[Resource::event_slots]=slots;return c;
}
uint64_t read_sse(const uint8_t* p){uint64_t v=0;for(unsigned k=0;k<8;k++)v|=uint64_t(p[k])<<(8*k);return v;}
int main(int argc,char** argv){try{
    need(argc==6,"usage: provider_retained_real alg.so source4.yuv ref.yuv oracle.bin selected.bin");
    auto before=discover_host(1);
    auto raw=read(argv[2]),ref=read(argv[3]),oracle=read(argv[4]);constexpr size_t frame=3110400;
    need(raw.size()==4*frame&&ref.size()==frame&&oracle.size()==49344,"actual pinned fixture shape");
    need(!before.lanes.empty(),"CPU affinity");int cpu=before.lanes.front().logical;
    std::vector<Group> g;g.reserve(12);
    for(unsigned sb=0;sb<4;sb++)for(unsigned plane=0;plane<3;plane++){
        g.emplace_back();auto& x=g.back();unsigned n=plane?32:64,pw=plane?960:1920;
        size_t off=plane==0?0:plane==1?2073600:2592000;
        for(unsigned row=0;row<n;row++){
            size_t k=off+row*pw+sb*n;
            x.src.insert(x.src.end(),raw.begin()+frame+k,raw.begin()+frame+k+n);
            x.pred.insert(x.pred.end(),ref.begin()+k,ref.begin()+k+n);
        }
        x.g.count=2;x.g.qindex=208;x.g.pixels=n*n;x.g.source=x.src.data();x.g.prediction=x.pred.data();
        for(unsigned v=0;v<2;v++){
            auto& c=x.g.coeff[v];c.tx_size=n;c.eob=4;c.scan[0]=int(sb)-2;c.scan[1]=v?2:-1;c.scan[3]=plane+1;
        }
    }
    HostAdapter provider(argv[1],cpu,g);
    // Full retained accounting includes fixed provider result buffers and
    // a dedicated gather buffer per group; credit model, not process RSS.
    const auto work=budget(2*sizeof(gav1_score_result),1),release=budget(sizeof(gav1_score_result),1);
    auto kept=work;kept[Resource::event_slots]=0;
    CreditLedger ledger(budget(6*sizeof(gav1_score_result),4));
    uint64_t pressure=0,actual_candidates=0,chosen=0,event=0,peak=0;size_t offset=0;Bytes output;
    for(unsigned k=0;k<g.size();k+=2){
        auto p0=ledger.operation(event+1),p1=ledger.operation(event+2);Operation ops[]={p0,p1};
        VersionLifetime a({1,k+1,1},p0),b({1,k+2,1},p1),c({1,100+k,1},ledger.operation(event+10));VersionLifetime* v[]={&a,&b};
        auto x=ledger.admit_retained(work,kept,release,a),y=ledger.admit_retained(work,kept,release,b);
        need(x&&y,"two retained producer admissions");Ticket tickets[]={*x,*y};
        const auto full=ledger.used();
        need(!ledger.admit(budget(0,1),ledger.operation(event+11))&&!ledger.admit_retained(work,kept,release,c)&&ledger.used()==full,"ordinary work cannot steal reserved capacity");
        ++pressure;peak=std::max<uint64_t>(peak,ledger.live());
        for(unsigned i=0;i<2;i++){
            ++event;const auto e=complete(provider,1,ops[i],{i,k+i,0},v[i]->id(),true);
            ledger.complete(tickets[i],e);v[i]->publish(e);
        }
        for(unsigned i=0;i<2;i++){
            auto& s=provider.slots[i];need(s.retained&&!s.selected,"retained actual results");
            const size_t n=g[k+i].g.pixels;size_t start=offset;
            // Compare all real provider summaries and pixels to the
            // previously frozen independent serial numeric reference.
            for(unsigned j=0;j<2;j++){
                const auto& r=s.result[j];
                need(offset+8+n<=oracle.size()&&r.pixels==n&&r.sse==read_sse(oracle.data()+offset),"oracle summary");
                need(!std::memcmp(r.recon,oracle.data()+offset+8,n),"oracle recon");
                offset+=8+n;++actual_candidates;
            }
            unsigned sel=s.result[1].sse<s.result[0].sse?1:0;
            need(sel==(read_sse(oracle.data()+start+8+n)<read_sse(oracle.data()+start)?1u:0u),"oracle choice");
            auto consumer=ledger.operation(++event);v[i]->acquire(consumer);v[i]->seal();ledger.begin_release(tickets[i],*v[i],consumer);
            const auto e=complete(provider,2,consumer,{i,k+i,sel},v[i]->id(),false);
            need(s.selected&&s.gathered.sse==s.result[sel].sse&&s.gathered.pixels==n,"actual gather summary");
            need(!std::memcmp(s.gathered.recon,oracle.data()+start+sel*(8+n)+8,n),"selected oracle pixels");
            output.insert(output.end(),s.gathered.recon,s.gathered.recon+n);
            v[i]->release(consumer,e);v[i]->commit();
            // Actual adapter release before ledger retirement; the next
            // producer may reuse the slot only after this completed event.
            s.retained=false;s.selected=false;ledger.finish_release(tickets[i],e,*v[i]);++chosen;
        }
        need(!ledger.live()&&ledger.used()==Credits{},"exact credit return");
    }
    need(offset==oracle.size()&&actual_candidates==24&&chosen==12&&pressure==6&&provider.score_calls==12&&provider.gather_calls==12,"actual counts");
    std::ofstream f(argv[5],std::ios::binary);f.write(reinterpret_cast<const char*>(output.data()),output.size());need(bool(f),"output");
    auto after=discover_host(2);
    std::cout<<"{\"groups\":"<<provider.score_calls<<",\"candidates\":"<<actual_candidates<<",\"gathers\":"<<chosen<<",\"actual_completion_events\":"<<event<<",\"capacity_rejections\":"<<pressure<<",\"peak_retained\":"<<peak<<",\"selected_bytes\":"<<output.size()<<",\"ledger_live\":"<<ledger.live()<<",\"all_reference_exact\":true,\"swap_quiet\":"<<(swap_quiet(before,after)?"true":"false")<<"}\n";
    return 0;
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
