#include "gav1/cuda_provider.hpp"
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
        need(argc==6,"usage: cuda_dynamic_real cubin native.so source4.yuv ref.yuv selected.bin");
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

        constexpr unsigned rounds=8;
        Bytes canonical;
        for(auto& g:desc){(void)g;}
        for(unsigned i=0;i<64;i++){
            auto& r=oracle[2*i+choice[i]];
            canonical.insert(canonical.end(),r.recon,r.recon+r.pixels);
        }
        bool rejected=false;
        try{CudaFrontier p(argv[1],1920,1080,source,ref,CudaFrontierLimits{1,1,1,1,1});}
        catch(const std::exception&){rejected=true;}
        need(rejected,"insufficient device budget");
        for(auto limits:{CudaFrontierLimits{8*1024*1024,256*1024,1024*1024,1,8},
                         CudaFrontierLimits{12*1024*1024,512*1024,4*1024*1024,2,16},
                         CudaFrontierLimits{8*1024*1024,128*1024,1024*1024,4,32}}){
            CudaFrontier p(argv[1],1920,1080,source,ref,limits);
            auto initial=p.stats();unsigned slots=initial.admitted_slots,groups=initial.admitted_groups;
            need(slots&&groups&&slots<=limits.max_slots&&groups<=limits.max_groups,"actual layout");
            need(initial.device_bytes+initial.scratch_bound<=limits.device_bytes&&initial.pinned_bytes<=limits.pinned_bytes&&initial.scratch_bound<=limits.scratch_bytes,"physical allocation budget");
            struct Active {unsigned index,start,count;std::shared_ptr<ResidentBatch> batch;SelectionBatch selected;};
            std::vector<Active> active;std::map<unsigned,Bytes> output;
            unsigned per=(64+groups-1)/groups,total=per*rounds,next=0,done=0,pressure=0;
            uint64_t candidates=0,selected_count=0,polls=0;
            auto started=std::chrono::steady_clock::now();
            while(done<total){
                bool progress=false;
                while(next<total){
                    unsigned start=(next%per)*groups,count=std::min(groups,64-start);
                    auto b=p.reserve_resident(std::span(rd).subspan(start,count));
                    if(!b){++pressure;break;}
                    b->start();active.push_back({next,start,count,std::move(b),{}});
                    ++next;candidates+=2*count;progress=true;
                }
                for(auto it=active.begin();it!=active.end();){
                    ++polls;
                    if(!it->selected.event){
                        if(!it->batch->ready()){++it;continue;}
                        it->batch->retire();
                        auto summary=it->batch->summaries();need(summary.size()==2*it->count,"summary shape");
                        std::vector<uint32_t> choices;
                        for(unsigned i=0;i<it->count;i++){
                            auto base=it->start+i;
                            for(unsigned j=0;j<2;j++){
                                auto s=summary[2*i+j];auto& r=oracle[2*base+j];
                                need(s.error==r.error&&s.pixels==r.pixels&&s.sse==r.sse,"real summary exact");
                            }
                            choices.push_back(choice[base]);
                        }
                        it->selected=it->batch->select(choices);it->selected.event->start();progress=true;++it;continue;
                    }
                    if(!it->selected.event->ready()){++it;continue;}
                    it->selected.event->retire();
                    auto& r=*it->selected.results;need(r.size()==it->count,"selected shape");
                    Bytes bytes;
                    for(unsigned i=0;i<it->count;i++){
                        auto base=it->start+i;
                        need(equal(r[i],oracle[2*base+choice[base]]),"actual selected pixels exact");
                        bytes.insert(bytes.end(),r[i].recon,r[i].recon+r[i].pixels);
                    }
                    need(output.emplace(it->index,std::move(bytes)).second,"selected order");
                    selected_count+=it->count;++done;it=active.erase(it);progress=true;
                }
                need(std::chrono::steady_clock::now()-started<std::chrono::seconds(40),"progress timeout");
                if(!progress)std::this_thread::yield();
            }
            Bytes got,want;
            for(auto& [i,b]:output){(void)i;got.insert(got.end(),b.begin(),b.end());}
            for(unsigned i=0;i<rounds;i++)want.insert(want.end(),canonical.begin(),canonical.end());
            need(got==want&&next==total&&active.empty()&&pressure>0,"rolling exact pressure");
            need(candidates==128*rounds&&selected_count==64*rounds,"useful work");
            auto ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-started).count();
            p.close();auto st=p.stats();
            need(st.context_destroyed&&!st.cleanup_errors&&st.peak_reserved==slots,"teardown and full slot use");
            std::cout<<"{\"max_slots\":"<<limits.max_slots<<",\"max_groups\":"<<limits.max_groups
              <<",\"slots\":"<<slots<<",\"groups\":"<<groups<<",\"device_cap\":"<<limits.device_bytes
              <<",\"pinned_cap\":"<<limits.pinned_bytes<<",\"scratch_cap\":"<<limits.scratch_bytes
              <<",\"device_bytes\":"<<st.device_bytes<<",\"pinned_bytes\":"<<st.pinned_bytes<<",\"scratch_bound\":"<<st.scratch_bound
              <<",\"candidate_count\":"<<candidates<<",\"selected_count\":"<<selected_count<<",\"batches\":"<<st.batches
              <<",\"slot_pressure\":"<<pressure<<",\"peak_reserved\":"<<st.peak_reserved<<",\"polls\":"<<polls<<",\"frame_h2d\":"<<st.frame_h2d
              <<",\"h2d\":"<<st.h2d<<",\"d2h\":"<<st.d2h<<",\"wall_ns\":"<<ns
              <<",\"exact\":true,\"context_destroyed\":true,\"insufficient_budget_rejected\":true}\n";
        }
        std::ofstream f(argv[5],std::ios::binary);f.write(reinterpret_cast<const char*>(canonical.data()),canonical.size());need(bool(f),"selected output");
        return 0;
    }catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}
}
