#include "integer_search.hpp"
#include <chrono>
#include <fstream>
#include <iostream>
using namespace gav1::r5::motion;using namespace hetero;
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
int main(int argc,char** argv){try{
    need(argc==5,"source-reference pairs and output paths");ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;
    p.admitted[Resource::device_bytes]=64*1024*1024;p.admitted[Resource::host_bytes]=p.admitted[Resource::pinned_bytes]=8*1024*1024;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=1;
    constexpr unsigned W=640,H=384,N=W*H/256;
    IntegerSearch gpu(p,W,H,true);auto caps=p.admitted;caps[Resource::device_bytes]-=gpu.device_bytes();caps[Resource::host_bytes]-=gpu.pinned_bytes();caps[Resource::pinned_bytes]-=gpu.pinned_bytes();CreditLedger ledger(caps);
    Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;c[Resource::host_bytes]=N*(sizeof(Top)+sizeof(HalfTop));
    for(unsigned i=0;i<2;++i){
        std::vector<uint8_t> src(W*H),ref(W*H);std::vector<Top> out(N);std::vector<HalfTop> half(N);
        std::ifstream f(argv[1+2*i],std::ios::binary);f.read(reinterpret_cast<char*>(ref.data()),ref.size());f.read(reinterpret_cast<char*>(src.data()),src.size());need(bool(f)&&f.peek()==EOF,"exact luma pair");
        auto op=ledger.operation(i+1);auto t=ledger.admit(c,op);need(bool(t),"admission");auto e=gpu.submit(op,src,ref,out,half);
        auto end=std::chrono::steady_clock::now()+std::chrono::seconds(20);
        for(;;){if(auto pr=e->proof()){ledger.complete(*t,*pr);break;}need(e->poll()!=EventStatus::failed&&std::chrono::steady_clock::now()<end,"motion failure");std::this_thread::yield();}
        for(unsigned k=0;k<N;++k)need(out[k][0].sad!=invalid&&half[k][0].satd!=invalid&&out[k][4].dx==0&&out[k][4].dy==0&&half[k][4].dx2==0&&half[k][4].dy2==0,"shortlist");
        std::ofstream o(argv[2+2*i],std::ios::binary);o.write(reinterpret_cast<const char*>(out.data()),N*sizeof(Top));o.write(reinterpret_cast<const char*>(half.data()),N*sizeof(HalfTop));need(bool(o),"write shortlist");
        std::cout<<"B02_OPEN_PAIR blocks="<<N<<" integer_half=1\n";
    }
    need(ledger.live()==0&&ledger.used()==Credits{}&&gpu.close(),"terminal");
    std::cout<<"B02_OPEN_PASS pairs=2 blocks="<<2*N<<"\n";
}catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}}
