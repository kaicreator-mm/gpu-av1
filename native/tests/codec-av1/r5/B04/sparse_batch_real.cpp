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
gav1_sparse_coeff project_cpu(const Block& b){
    constexpr int scan[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
    gav1_sparse_coeff c{};c.tx_size=b.coeff.tx_size;int n=c.tx_size;
    for(int k=0;k<16;++k){
        int u=scan[k]%32,v=scan[k]/32;long long sum=0;
        for(int y=0;y<n;++y)for(int x=0;x<n;++x){
            int bx=u?co((2*x+1)*u*64/n):co(32),by=v?co((2*y+1)*v*64/n):co(32);
            sum+=static_cast<long long>(int(b.source[y*n+x])-int(b.prediction[y*n+x]))*bx*by;
        }
        auto num=sum*256*(n/16),den=static_cast<long long>(n)*n*4096*4096*(k?AC[b.qindex]:DC[b.qindex]);
        auto q=num>=0?(num+den/2)/den:-((-num+den/2)/den);long long cap=k?63:1023;
        c.scan[k]=std::clamp(q,-cap,cap);if(c.scan[k])c.eob=k+1;
    }return c;
}
int main(int argc,char** argv){try{
    need(argc==2||argc==3,"cubin [historical luma] args");
    ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=64*1024*1024;p.admitted[Resource::scratch_bytes]=32*1024*1024;p.admitted[Resource::host_bytes]=p.admitted[Resource::pinned_bytes]=8*1024*1024;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=1;
    auto bad=p;bad.admitted[Resource::device_bytes]=1;reject([&]{Batch x(bad,64,argv[1]);});
    Batch batch(p,64,argv[1],true);auto caps=batch.work_credits();CreditLedger ledger(caps);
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
    unsigned forward_count=0,forward_valid=0,forward_err=0,improved=0,real_count=0;
    std::vector<uint8_t> raw;
    if(argc==3){std::ifstream f(argv[2],std::ios::binary);raw.resize(2*640*384);f.read(reinterpret_cast<char*>(raw.data()),raw.size());need(f.gcount()==std::streamsize(raw.size()),"historical luma extent");}
    // Fixed 64 mixed ready blocks per case: zero, signed DC, low frequency,
    // seeded random and retained historical frame pair (if supplied).
    for(unsigned scenario=0;scenario<(raw.empty()?4u:5u);++scenario){
        constexpr unsigned count=64;
        std::vector<std::vector<uint8_t>> src(count),pred(count);std::vector<Block> blocks(count);
        std::vector<Result> out(count),expected;std::vector<gav1_sparse_coeff> proposed(count),ref;
        for(unsigned i=0;i<count;++i){
            auto& b=blocks[i];int n=16<<(i%3);b.coeff.tx_size=n;b.qindex=std::array<unsigned,4>{32,128,208,240}[i%4];b.ordinal=10000+forward_count++;
            src[i].resize(n*n);pred[i].resize(n*n);out[i].recon.reserve(n*n);
            for(int y=0;y<n;++y)for(int x=0;x<n;++x){
                int z=y*n+x;int p=128,s=p;
                if(scenario==1)s=p+(i%2?20:-20);
                if(scenario==2)s=std::clamp(p+(co((2*x+1)*64/n)*24)/4096,0,255);
                if(scenario==3){p=rng()%256;s=rng()%256;}
                if(scenario==4){int u=(i*17)%(641-n),v=(i*11)%(385-n),j=(v+y)*640+u+x;p=raw[j];s=raw[640*384+j];}
                src[i][z]=s;pred[i][z]=p;
            }
            if(scenario==4)++real_count;
            b.source=src[i];b.prediction=pred[i];auto c=project_cpu(b);ref.push_back(c);auto copy=b;copy.coeff=c;expected.push_back(reference(copy));
        }
        auto op=ledger.operation(1000+scenario);auto charge=one;for(auto& b:blocks)charge[Resource::host_bytes]+=b.coeff.tx_size*b.coeff.tx_size+sizeof(gav1_sparse_coeff);
        auto ticket=ledger.admit(charge,op);need(bool(ticket),"projection admit");
        auto event=batch.submit(op,blocks,out,proposed);auto proof=wait(*event);ledger.complete(*ticket,proof);
        need(out==expected,"projection reconstruction parity");
        for(unsigned i=0;i<count;++i){
            auto& c=proposed[i];need(c.tx_size==ref[i].tx_size&&c.eob==ref[i].eob&&std::equal(c.scan,c.scan+16,ref[i].scan),"projection coefficient parity");
            if(out[i].status){++forward_err;need(out[i].recon.empty(),"projection failed recon");}
            else{
                ++forward_valid;int zero=0;for(size_t j=0;j<src[i].size();++j){int d=int(src[i][j])-pred[i][j];zero+=d*d;}
                if(out[i].sse<zero)++improved;
                if(scenario==0)need(c.eob==0&&out[i].sse==0,"zero proposal");
                if(scenario==1||scenario==2)need(out[i].sse<zero,"structured residual reduction");
            }
        }
        std::cout<<"B04_PROJECT_CASE scenario="<<scenario<<" count="<<count<<" exact=1\n";
    }
    std::cout<<"B04_PROJECT count="<<forward_count<<" valid="<<forward_valid<<" rejected="<<forward_err<<" improved="<<improved<<" historical="<<real_count<<" exact=1 PASS\n";
    need(ok&&err&&ledger.used()==Credits{}&&ledger.live()==0&&batch.close(),"terminal and coverage");
    std::cout<<"B04_SPARSE checks="<<checks<<" waves="<<waves<<" candidates="<<total<<" tx16="<<shape[0]<<" tx32="<<shape[1]<<" tx64="<<shape[2]<<" valid="<<ok<<" arithmetic_reject="<<err<<" device="<<batch.device_bytes()<<" pinned="<<batch.pinned_bytes()<<" scratch="<<batch.scratch_bytes()<<" exact=1 PASS\n";
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
