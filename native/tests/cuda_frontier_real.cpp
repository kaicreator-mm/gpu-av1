#include "gav1/cuda_provider.hpp"
#include "gav1/score.h"
#include <fstream>
#include <iostream>
#include <iterator>
#include <stdexcept>
#include <array>
#include <cstring>
#include <chrono>
#include <sched.h>
using namespace gav1;
using Bytes=std::vector<uint8_t>;
void need(bool v,const char* s){if(!v)throw std::runtime_error(s);}
Bytes read(const char* f){std::ifstream s(f,std::ios::binary);need(bool(s),"input file");return {std::istreambuf_iterator<char>(s),{}};}
void append(Bytes& dst,const gav1_score_result& r){
    need(!r.error&&r.pixels,"unexpected arithmetic failure");
    for(unsigned i=0;i<8;i++)dst.push_back((r.sse>>(8*i))&255);
    dst.insert(dst.end(),r.recon,r.recon+r.pixels);
}
struct Group {Bytes src,pred;gav1_score_group g{};};
int main(int argc,char** argv){
    try{
        need(argc==7,"usage: cuda_frontier_real cubin native.so source4.yuv ref.yuv oracle.bin output.bin");
        auto raw=read(argv[3]),ref=read(argv[4]),expected=read(argv[5]);constexpr size_t frame=3110400;
        need(raw.size()==4*frame&&ref.size()==frame&&expected.size()==49344,"fixture shape");
        std::array<Group,12> groups;std::array<gav1_score_group,12> descriptors;
        for(unsigned sb=0;sb<4;sb++)for(unsigned p=0;p<3;p++){
            auto& x=groups[sb*3+p];unsigned n=p?32:64,pw=p?960:1920;
            size_t offset=p==0?0:p==1?2073600:2592000;
            for(unsigned row=0;row<n;row++){
                size_t k=offset+row*pw+sb*n;
                x.src.insert(x.src.end(),raw.begin()+frame+k,raw.begin()+frame+k+n);
                x.pred.insert(x.pred.end(),ref.begin()+k,ref.begin()+k+n);
            }
            x.g.count=2;x.g.qindex=208;x.g.source=x.src.data();x.g.prediction=x.pred.data();x.g.pixels=n*n;
            for(unsigned j=0;j<2;j++){
                auto& c=x.g.coeff[j];c.tx_size=n;c.eob=4;c.scan[0]=int(sb)-2;c.scan[1]=j?2:-1;c.scan[3]=p+1;
            }
            descriptors[sb*3+p]=x.g;
        }
        CudaFrontier provider(argv[1]);Bytes gpu,mixed;
        auto invalid=descriptors[0];invalid.qindex=0;bool rejected=false;
        try{provider.reserve(std::span(&invalid,1));}catch(const std::exception&){rejected=true;}
        need(rejected&&!provider.stats().poisoned,"invalid descriptor rejection");
        {
            Continuous pipe(1,4,2*1024*1024);
            for(size_t i=0;i<descriptors.size();i+=3){
                auto span=std::span(descriptors).subspan(i,3);
                auto b=provider.reserve(span);
                while(!b.event){need(pipe.progress(true),"slot progress");b=provider.reserve(span);}
                uint64_t ticket=0;auto result=b.results;
                Job job{{},b.input_bytes+b.output_bytes+6*sizeof(gav1_score_result),{},[&,result]{
                    need(result->size()==6,"six results");for(auto& v:*result)append(gpu,v);
                },b.event};
                while(!pipe.submit(std::move(job),ticket))need(pipe.progress(true),"runtime progress");
                pipe.progress(false);
            }
            pipe.drain();auto s=pipe.stats();
            need(s.external_started==4&&s.external_completed==4&&s.committed==4,"GPU completion count");
            need(gpu==expected,"GPU oracle mismatch");
            std::cout<<"{\"mode\":\"gpu\",\"tasks\":"<<s.committed<<",\"external\":"<<s.external_completed<<",\"peak_external\":"<<s.peak_external<<"}\n";
        }
        // Separate actual mixed run with disjoint work: even group on GPU,
        // odd on the qualified persistent native CPU score provider.
        {
            cpu_set_t allowed;CPU_ZERO(&allowed);need(sched_getaffinity(0,sizeof allowed,&allowed)==0,"CPU affinity");
            int cpu=-1;for(int i=0;i<CPU_SETSIZE;i++)if(CPU_ISSET(i,&allowed)){cpu=i;break;}
            need(cpu>=0,"CPU available");gav1_score_pool* pool=nullptr;
            need(gav1_score_create(argv[2],&cpu,1,&pool)==GAV1_OK,"CPU provider");
            std::unique_ptr<gav1_score_pool,decltype(&gav1_score_destroy)> owner(pool,gav1_score_destroy);
            Continuous pipe(1,4,2*1024*1024);
            for(size_t i=0;i<descriptors.size();i++){
                Job job{};auto result=std::make_shared<std::vector<gav1_score_result>>(2);
                job.bytes=2*descriptors[i].pixels+2*sizeof(gav1_score_result)+256;
                if(i%2==0){
                    auto span=std::span(descriptors).subspan(i,1);auto b=provider.reserve(span);
                    while(!b.event){need(pipe.progress(true),"mixed slot progress");b=provider.reserve(span);}
                    job.external=b.event;result=b.results;
                }else{
                    job.compute=[&,i,result]{
                        uint64_t t=0;need(gav1_score_submit(pool,&descriptors[i],1,&t)==GAV1_OK,"CPU submit");
                        need(gav1_score_consume(pool,t,0,result->data(),2)==GAV1_OK,"CPU consume");
                    };
                }
                job.commit=[&,result]{need(result->size()==2,"mixed size");for(auto& v:*result)append(mixed,v);};
                uint64_t t=0;while(!pipe.submit(std::move(job),t))need(pipe.progress(true),"mixed runtime progress");
                pipe.progress(false);
            }
            pipe.drain();auto s=pipe.stats();need(s.external_completed==6&&s.committed==12,"mixed completion count");
            need(mixed==expected,"mixed oracle mismatch");gav1_score_stats cpu_stats{};
            need(gav1_score_get_stats(pool,&cpu_stats)==GAV1_OK&&cpu_stats.candidates==12,"CPU actual work");
            std::cout<<"{\"mode\":\"mixed\",\"tasks\":"<<s.committed<<",\"external\":"<<s.external_completed<<",\"peak_external\":"<<s.peak_external<<",\"cpu_candidates\":"<<cpu_stats.candidates<<"}\n";
        }
        // Actual wide batches: 32 groups / 64 candidates each, across
        // independent real source/reference crops at TX16/32/64. Compare
        // every candidate to the existing qualified CPU provider.
        {
            std::array<Group,64> wide;std::array<gav1_score_group,64> desc;
            for(unsigned i=0;i<wide.size();i++){
                auto& x=wide[i];unsigned p=i%3,n=(i%4==0?16:i%4==1?64:32);
                unsigned pw=p?960:1920,ph=p?540:1080;
                unsigned bx=(i*3)%(pw/n),by=(i*5)%(ph/n);
                size_t offset=p==0?0:p==1?2073600:2592000;
                for(unsigned row=0;row<n;row++){
                    size_t k=offset+(by*n+row)*pw+bx*n;
                    x.src.insert(x.src.end(),raw.begin()+frame+k,raw.begin()+frame+k+n);
                    x.pred.insert(x.pred.end(),ref.begin()+k,ref.begin()+k+n);
                }
                x.g.count=2;x.g.qindex=208;x.g.source=x.src.data();x.g.prediction=x.pred.data();x.g.pixels=n*n;
                for(unsigned j=0;j<2;j++){
                    auto& c=x.g.coeff[j];c.tx_size=n;c.eob=4;c.scan[0]=int(i%5)-2;c.scan[1]=j?2:-1;c.scan[3]=p+1;
                }
                desc[i]=x.g;
            }
            cpu_set_t allowed;CPU_ZERO(&allowed);need(sched_getaffinity(0,sizeof allowed,&allowed)==0,"wide CPU affinity");
            int cpu=-1;for(int i=0;i<CPU_SETSIZE;i++)if(CPU_ISSET(i,&allowed)){cpu=i;break;}
            gav1_score_pool* pool=nullptr;need(cpu>=0&&gav1_score_create(argv[2],&cpu,1,&pool)==GAV1_OK,"wide CPU provider");
            std::unique_ptr<gav1_score_pool,decltype(&gav1_score_destroy)> owner(pool,gav1_score_destroy);
            Bytes oracle,actual;
            for(size_t i=0;i<desc.size();i++){
                uint64_t ticket=0;std::array<gav1_score_result,2> v{};
                need(gav1_score_submit(pool,&desc[i],1,&ticket)==GAV1_OK&&gav1_score_consume(pool,ticket,0,v.data(),2)==GAV1_OK,"wide CPU oracle");
                for(auto& z:v)append(oracle,z);
            }
            Continuous pipe(1,4,2*1024*1024);
            auto first=provider.reserve(std::span(desc).first(32));
            auto second=provider.reserve(std::span(desc).last(32));
            need(first.event&&second.event&&!provider.reserve(std::span(desc).first(1)).event,"wide slot pressure");
            for(auto* b:{&first,&second}){
                uint64_t t=0;auto result=b->results;
                need(pipe.submit({{},b->input_bytes+b->output_bytes+64*sizeof(gav1_score_result),{},[&,result]{
                    need(result->size()==64,"wide result count");for(auto& z:*result)append(actual,z);
                },b->event},t),"wide admission");
            }
            pipe.drain();auto s=pipe.stats();
            need(actual==oracle&&s.external_completed==2&&s.peak_external==2,"wide exact/slots");
            std::ofstream f(std::string(argv[6])+".wide",std::ios::binary);f.write(reinterpret_cast<char*>(actual.data()),actual.size());need(bool(f),"wide output");
            std::cout<<"{\"mode\":\"wide\",\"groups\":64,\"candidates\":128,\"max_grid\":64,\"peak_external\":"<<s.peak_external<<",\"output_bytes\":"<<actual.size()<<",\"exact_cpu\":true}\n";
        }
        provider.close();auto s=provider.stats();
        need(s.context_destroyed&&!s.cleanup_errors&&!s.poisoned&&s.candidates==164&&s.completed==12,"provider retirement");
        std::ofstream f(argv[6],std::ios::binary);f.write(reinterpret_cast<char*>(mixed.data()),mixed.size());need(bool(f),"output");
        std::cout<<"{\"physical_cuda\":true,\"batches\":"<<s.batches<<",\"completed\":"<<s.completed<<",\"candidates\":"<<s.candidates<<",\"h2d\":"<<s.h2d<<",\"d2h\":"<<s.d2h<<",\"sentinel_bytes\":"<<s.sentinel_bytes<<",\"device_bytes\":"<<s.device_bytes<<",\"pinned_bytes\":"<<s.pinned_bytes<<",\"scratch_bound\":"<<s.scratch_bound<<",\"peak_reserved\":"<<s.peak_reserved<<",\"context_destroyed\":true,\"cleanup_errors\":0}\n";
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
