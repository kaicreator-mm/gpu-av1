#include "sparse_batch.hpp"
#include "inverse.cu"
#include <chrono>
#include <iostream>
#include <random>
#include <thread>
using namespace gav1::r5::tx;using namespace hetero;
unsigned checks=0;void need(bool b,const char* s){++checks;if(!b)throw std::runtime_error(s);}
template<class F>void reject(F f){bool b=false;try{f();}catch(const std::exception&){b=true;}need(b,"expected reject");}
CompletionProof wait(CompletionEvent& e){auto end=std::chrono::steady_clock::now()+std::chrono::seconds(20);while(std::chrono::steady_clock::now()<end){if(auto p=e.proof())return *p;if(e.poll()==EventStatus::failed)throw std::runtime_error("batch failed");std::this_thread::yield();}throw std::runtime_error("timeout");}
Result reference(const Block& b){
    std::array<int,IN> in{};std::array<int,OUT> out{};unsigned n=b.coeff.tx_size,t=std::min(n,32u);
    in[0]=n;in[1]=b.qindex;in[2]=b.ordinal;
    need(gav1_coeff_unpack(&b.coeff,in.data()+3,t*t)==GAV1_OK,"CPU unpack");
    for(unsigned i=0;i<n*n;++i)in[1027+i]=b.prediction[i];
    inverse_one(in.data(),out.data(),0);
    Result r{};r.ordinal=out[0];r.status=out[1];
    if(!r.status){r.sse=0;for(unsigned i=0;i<n*n;++i){int v=out[5122+i];need(v>=0&&v<=255,"CPU pixel");r.recon.push_back(v);int d=int(b.source[i])-v;r.sse+=d*d;}}
    return r;
}
int main(int argc,char** argv){try{
    need(argc==2,"cubin arg");
    ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=64*1024*1024;p.admitted[Resource::scratch_bytes]=32*1024*1024;p.admitted[Resource::host_bytes]=p.admitted[Resource::pinned_bytes]=8*1024*1024;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=1;
    auto bad=p;bad.admitted[Resource::device_bytes]=1;reject([&]{Batch x(bad,64,argv[1]);});
    Batch batch(p,64,argv[1]);auto caps=batch.work_credits();CreditLedger ledger(caps);
    Credits one{};one[Resource::task_slots]=one[Resource::event_slots]=1;
    std::mt19937 rng(419);unsigned ok=0,err=0,total=0,waves=0,shape[3]{};
    for(unsigned count:{1u,8u,32u,64u})for(unsigned rep=0;rep<4;++rep){
        std::vector<std::vector<uint8_t>> src(count),pred(count);std::vector<Block> blocks(count);std::vector<Result> results(count),expected;expected.reserve(count);
        for(unsigned i=0;i<count;++i){auto& b=blocks[i];unsigned k=(i+rep)%3,n=16u<<k;++shape[k];b.coeff.tx_size=n;b.qindex=std::array<unsigned,4>{32,128,208,240}[(i+rep)%4];b.ordinal=++total;
            src[i].resize(n*n);pred[i].resize(n*n);for(auto& x:src[i])x=uint8_t(rng());for(auto& x:pred[i])x=uint8_t(rng());b.source=src[i];b.prediction=pred[i];
            switch((i+rep)%5){case 0:break;case 1:b.coeff.scan[0]=12;b.coeff.eob=1;break;case 2:b.coeff.scan[0]=1023;for(unsigned j=1;j<16;++j)b.coeff.scan[j]=63;b.coeff.eob=16;break;case 3:b.coeff.scan[0]=-1023;for(unsigned j=1;j<16;++j)b.coeff.scan[j]=-63;b.coeff.eob=16;break;default:for(unsigned j=0;j<16;++j){b.coeff.scan[j]=int(rng()%17)-8;if(b.coeff.scan[j])b.coeff.eob=j+1;}break;}
            expected.push_back(reference(b));
        }
        auto op=ledger.operation(++waves);auto charge=one;for(auto& b:blocks)charge[Resource::host_bytes]+=b.coeff.tx_size*b.coeff.tx_size;
        auto t=ledger.admit(charge,op);need(bool(t),"admit");
        reject([&]{batch.submit(op,blocks,results);});
        for(size_t i=0;i<results.size();++i){results[i].recon.reserve(blocks[i].coeff.tx_size*blocks[i].coeff.tx_size);}
        auto invalid=blocks;invalid[0].coeff.eob=17;reject([&]{batch.submit(op,invalid,results);});
        auto event=batch.submit(op,blocks,results);auto proof=wait(*event);ledger.complete(*t,proof);
        need(results==expected,"mixed reconstruction parity");for(auto& r:results)if(r.status){++err;need(r.recon.empty()&&r.sse==-1,"no failed recon payload");}else ++ok;
    }
    need(ok&&err&&ledger.used()==Credits{}&&ledger.live()==0&&batch.close(),"terminal and coverage");
    std::cout<<"B04_SPARSE checks="<<checks<<" waves="<<waves<<" candidates="<<total<<" tx16="<<shape[0]<<" tx32="<<shape[1]<<" tx64="<<shape[2]<<" valid="<<ok<<" arithmetic_reject="<<err<<" device="<<batch.device_bytes()<<" pinned="<<batch.pinned_bytes()<<" scratch="<<batch.scratch_bytes()<<" exact=1 PASS\n";
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
