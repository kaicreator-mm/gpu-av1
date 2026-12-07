#include "gav1/cuda_provider.hpp"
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
bool equal(const gav1_score_result& a,const gav1_score_result& b){return a.error==b.error&&a.pixels==b.pixels&&a.sse==b.sse&&!std::memcmp(a.recon,b.recon,a.pixels);}
struct Group {Bytes src,pred;gav1_score_group g{};};
int main(int argc,char** argv){
    try{
        need(argc==6,"usage: cuda_resident_real cubin native.so source4.yuv ref.yuv selected.bin");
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
        constexpr unsigned rounds=64;
        auto print=[](const char* mode,const CudaFrontierStats& s){
            std::cout<<"{\"mode\":\""<<mode<<"\",\"batches\":"<<s.batches<<",\"completed\":"<<s.completed<<",\"candidates\":"<<s.candidates<<",\"h2d\":"<<s.h2d<<",\"d2h\":"<<s.d2h<<",\"frame_h2d\":"<<s.frame_h2d<<",\"summary_d2h\":"<<s.summary_d2h<<",\"selected_d2h\":"<<s.selected_d2h<<",\"selected_candidates\":"<<s.selected_candidates<<",\"device_bytes\":"<<s.device_bytes<<",\"pinned_bytes\":"<<s.pinned_bytes<<",\"scratch_bound\":"<<s.scratch_bound<<",\"sentinel_bytes\":"<<s.sentinel_bytes<<",\"peak_reserved\":"<<s.peak_reserved<<",\"context_destroyed\":"<<(s.context_destroyed?"true":"false")<<",\"cleanup_errors\":"<<s.cleanup_errors<<"}\n";
        };
        {
            CudaFrontier p(argv[1]);Continuous pipe(1,4,2*1024*1024);
            for(unsigned round=0;round<rounds;round++)for(unsigned k=0;k<2;k++){
                auto span=std::span(desc).subspan(32*k,32);auto b=p.reserve(span);
                while(!b.event){need(pipe.progress(true),"baseline pressure");b=p.reserve(span);}
                auto result=b.results;uint64_t t=0;
                Job j{{},b.input_bytes+b.output_bytes+64*sizeof(gav1_score_result),{},[&,k,result]{
                    need(result->size()==64,"baseline count");for(uint32_t i=0;i<64;i++)need(equal((*result)[i],oracle[64*k+i]),"baseline exact");
                },b.event};
                while(!pipe.submit(std::move(j),t))need(pipe.progress(true),"baseline queue");
                pipe.progress(false);
            }
            pipe.drain();need(pipe.stats().committed==2*rounds,"baseline commits");p.close();print("baseline",p.stats());
        }
        Bytes selected;
        {
            CudaFrontier p(argv[1],1920,1080,source,ref);Continuous pipe(1,4,2*1024*1024);
            // Invalid descriptor fails before slot publication; no poison.
            auto bad=rd[0];bad.src_x=1920;bool rejected=false;
            try{p.reserve_resident(std::span(&bad,1));}catch(const std::exception&){rejected=true;}
            need(rejected&&!p.stats().poisoned,"resident bounds");
            // Rolling admission: no round/window barrier. The owner
            // selects a completed summary, admits its selection event,
            // and refills the first freed device slot.
            struct Ready{unsigned index;uint64_t ticket;std::shared_ptr<ResidentBatch> batch;};
            std::vector<Ready> ready;
            unsigned next=0,consumed=0;uint64_t pressure=0;
            while(consumed<2*rounds){
                while(!ready.empty()){
                    auto entry=std::move(ready.front());ready.erase(ready.begin());
                    auto b=entry.batch;unsigned k=entry.index%2;
                    std::array<uint32_t,32> selected_ids{};
                    auto v=b->summaries();
                    for(unsigned i=0;i<32;i++){
                        selected_ids[i]=v[2*i+1].sse<v[2*i].sse?1:0;
                        need(selected_ids[i]==choice[32*k+i],"selection decision");
                    }
                    if(entry.index==0){
                        auto wrong=selected_ids;wrong[0]=2;bool fail=false;
                        try{b->select(wrong);}catch(const std::exception&){fail=true;}
                        need(fail,"invalid selection");
                    }
                    auto s=b->select(selected_ids);auto result=s.results;uint64_t t=0;
                    Job j{{{entry.ticket,ReadyAfter::committed}},32*4096+32*sizeof(gav1_score_result),{},[&,k,result,index=entry.index]{
                        need(result->size()==32,"selected count");
                        for(unsigned i=0;i<32;i++){auto& r=(*result)[i];need(equal(r,oracle[64*k+2*i+choice[32*k+i]]),"selected exact");
                            if(index<2)selected.insert(selected.end(),r.recon,r.recon+r.pixels);
                        }
                        ++consumed;
                    },s.event};
                    need(pipe.submit(std::move(j),t),"selection admission");
                }
                while(next<2*rounds){
                    unsigned index=next,k=index%2;
                    auto b=p.reserve_resident(std::span(rd).subspan(32*k,32));
                    if(!b){++pressure;break;}
                    auto t=std::make_shared<uint64_t>(0);
                    Job j{{},64*4096+8192,{},[&,k,index,b,t]{
                        auto v=b->summaries();need(v.size()==64,"summary count");
                        for(unsigned i=0;i<64;i++){auto& e=oracle[64*k+i];need(v[i].error==e.error&&v[i].pixels==e.pixels&&v[i].sse==e.sse,"summary exact");}
                        ready.push_back({index,*t,b});
                    },b};
                    if(!pipe.submit(std::move(j),*t))break;
                    ++next;
                }
                need(pipe.progress(true),"rolling progress");
            }
            need(next==2*rounds&&ready.empty()&&pressure>0,"rolling admission counts");
            auto ps=pipe.stats();
            std::cout<<"{\"mode\":\"rolling\",\"summary_batches\":"<<next<<",\"selection_batches\":"<<consumed<<",\"slot_backpressure\":"<<pressure<<",\"peak_external\":"<<ps.peak_external<<",\"peak_live\":"<<ps.peak_live<<",\"end_only_drain\":true}\n";
            pipe.drain();
            need(pipe.stats().committed==4*rounds&&pipe.stats().external_completed==4*rounds,"resident commits");
            p.close();print("resident",p.stats());
        }
        std::ofstream f(argv[5],std::ios::binary);f.write(reinterpret_cast<const char*>(selected.data()),selected.size());need(bool(f),"selected output");
        std::cout<<"{\"rounds\":"<<rounds<<",\"candidates_per_mode\":"<<128*rounds<<",\"selected_per_mode\":"<<64*rounds<<",\"selected_fixture_bytes\":"<<selected.size()<<",\"exact\":true}\n";
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
