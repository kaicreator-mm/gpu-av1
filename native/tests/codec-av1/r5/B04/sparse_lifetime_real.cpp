#include "sparse_batch.hpp"
#include <chrono>
#include <iostream>
#include <thread>
using namespace gav1::r5::tx;using namespace hetero;
unsigned checks=0;
void need(bool b,const char* m){++checks;if(!b)throw std::runtime_error(m);}
template<class F>void reject(F f){bool failed=false;try{f();}catch(const std::exception&){failed=true;}need(failed,"expected reject");}
CompletionProof wait(CompletionEvent& e){auto end=std::chrono::steady_clock::now()+std::chrono::seconds(20);while(std::chrono::steady_clock::now()<end){if(auto p=e.proof())return *p;if(e.poll()==EventStatus::failed)throw std::runtime_error("batch failed");std::this_thread::yield();}throw std::runtime_error("timeout");}
// Actual synchronous host consumer: proof only after reading/verifying the
// retained payload or freeing it, not a fabricated device completion.
class HostDone final:public CompletionEvent{
public:
    template<class F>HostDone(const Operation& op,F f):CompletionEvent(op){f();}
    EventStatus poll()override{return EventStatus::complete;}
    bool quiesce()noexcept override{return true;}
};
ResourceProfile profile(){ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=64*1024*1024;p.admitted[Resource::scratch_bytes]=32*1024*1024;p.admitted[Resource::host_bytes]=p.admitted[Resource::pinned_bytes]=8*1024*1024;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=2;return p;}
Credits one(){Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;return c;}
struct Fixture{
    std::vector<uint8_t> src=std::vector<uint8_t>(4096,148),pred=std::vector<uint8_t>(4096,128);
    Block b{};std::vector<Result> out=std::vector<Result>(1);std::vector<gav1_sparse_coeff> q=std::vector<gav1_sparse_coeff>(1);
    Fixture(){b.coeff.tx_size=64;b.qindex=208;b.ordinal=7;b.source=src;b.prediction=pred;out[0].recon.reserve(4096);out[0].recon.assign(4,99);out[0].ordinal=123;q[0].tx_size=16;}
};
int main(int argc,char** argv){try{
    need(argc==2,"cubin");
    {
        Batch batch(profile(),64,argv[1],true);auto caps=batch.work_credits();
        // Device provider has one actual lane; host consumer has separate
        // admitted task/event capacity within the original two-slot envelope.
        caps[Resource::task_slots]=caps[Resource::event_slots]=2;
        CreditLedger ledger(caps);
        for(unsigned i=1;i<=8;++i){
            Fixture f;auto op=ledger.operation(i*3);VersionLifetime v({41,3,i},op);
            Credits kept{};kept[Resource::host_bytes]=4096+sizeof(gav1_sparse_coeff);
            auto work=one();work[Resource::host_bytes]=kept[Resource::host_bytes];auto release=one();
            auto t=ledger.admit_retained(work,kept,release,v);need(bool(t),"retained admit");
            auto e=batch.submit(op,{&f.b,1},f.out,f.q);need(!v.available(),"not visible pre proof");
            auto reader=ledger.operation(i*3+1);reject([&]{v.acquire(reader);});
            reject([&]{batch.submit(op,{&f.b,1},f.out,f.q);});reject([&]{batch.close();});
            auto pr=wait(*e);v.publish(pr);v.commit();ledger.complete(*t,pr);
            need(v.available()&&ledger.used()[Resource::host_bytes]==kept[Resource::host_bytes]&&ledger.live()==1,"retained after completion");
            v.acquire(reader);v.seal();need(!v.can_retire(),"live reader");reject([&]{v.retire();});
            auto rt=ledger.admit(one(),reader);need(bool(rt),"reader admit");
            HostDone read(reader,[&]{need(f.out[0].ordinal==7&&f.out[0].status==0&&f.out[0].recon.size()==4096&&f.out[0].sse<4096*400&&f.q[0].tx_size==64,"actual consumed projection");});
            auto rp=wait(read);v.release(reader,rp);ledger.complete(*rt,rp);
            need(v.can_retire(),"retire ready");
            auto rel=ledger.operation(i*3+2);ledger.begin_release(*t,v,rel);
            HostDone free(rel,[&]{std::vector<Result>().swap(f.out);std::vector<gav1_sparse_coeff>().swap(f.q);});
            ledger.finish_release(*t,wait(free),v);
            need(!v.available()&&ledger.live()==0&&ledger.used()==Credits{},"released all");
        }
        need(batch.close(),"normal close");
    }
    for(unsigned phase=0;phase<2;++phase){
        Batch batch(profile(),64,argv[1],true);CreditLedger ledger(batch.work_credits());Fixture f;
        auto before=f.out;auto op=ledger.operation(1);VersionLifetime v({42,1,phase+1},op);
        Credits kept{};kept[Resource::host_bytes]=4096+sizeof(gav1_sparse_coeff);auto w=one();w[Resource::host_bytes]=kept[Resource::host_bytes];
        auto t=ledger.admit_retained(w,kept,one(),v);need(bool(t),"cancel admit");
        auto e=batch.submit(op,{&f.b,1},f.out,f.q);
        if(phase==0){need(e->quiesce(),"explicit actual quiescence");need(e->poll()==EventStatus::failed&&!e->proof(),"cancel not success");}
        else e.reset(); // Destructor must quiesce the submitted native operation.
        ledger.quarantine(*t);
        need(!v.available()&&!v.can_retire()&&f.out==before&&f.q[0].tx_size==16,"no publication on cancel");
        need(ledger.live()==1&&ledger.used()[Resource::host_bytes]==kept[Resource::host_bytes],"quarantine not fake release");
        reject([&]{batch.submit(op,{&f.b,1},f.out,f.q);});
        need(batch.close()&&batch.close(),"terminal safe close");
    }
    std::cout<<"B04_LIFETIME checks="<<checks<<" retained=8 cancelled=2 PASS\n";
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
