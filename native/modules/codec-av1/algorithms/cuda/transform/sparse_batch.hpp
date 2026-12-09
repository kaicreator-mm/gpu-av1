#pragma once
#include "gav1/data.h"
#include "hetero/cuda_driver.hpp"
#include "hetero/cuda_completion.hpp"
#include <array>
#include <cstring>
#include <fstream>
#include <memory>
#include <span>
#include <vector>
namespace gav1::r5::tx {
struct Block {gav1_sparse_coeff coeff{};uint32_t qindex{},ordinal{};std::span<const uint8_t> source,prediction;};
struct Result {uint32_t ordinal{},status{};int32_t sse{-1};std::vector<uint8_t> recon;bool operator==(const Result&)const=default;};
class Batch {
    using D=uint64_t;using V=void*;
    struct State {
        hetero::CudaDriver a;V ctx{},module{},fn{},stream{},event{},pin{};D in{},out{},offsets{};
        size_t capacity{},in_cap{},out_cap{},off_cap{},device{},pinned{},scratch{};
        bool busy{},terminal{},safe{};std::thread::id owner=std::this_thread::get_id();
        static void need(bool b,const char* msg){if(!b)throw std::logic_error(msg);}
        static void check(int rc,const char* msg){if(rc)throw std::runtime_error(std::string(msg)+":"+std::to_string(rc));}
        bool close()noexcept{
            if(owner!=std::this_thread::get_id())return false;
            if(terminal)return safe;
            terminal=true;if(!ctx){safe=true;return true;}
            bool ok=a.ctx_sync()==0;
            if(ok){auto pass=[&](int rc){if(rc)ok=false;};if(event)pass(a.event_destroy(event));if(stream)pass(a.stream_destroy(stream));
                for(D p:{in,out,offsets})if(p)pass(a.free(p));
                if(pin)pass(a.unpin(pin));
                if(module)pass(a.unload(module));}
            safe=a.ctx_destroy(ctx)==0&&ok;ctx=nullptr;return safe;
        }
        ~State(){close();}
    };
    std::shared_ptr<State> s_;
public:
    Batch(const hetero::ResourceProfile& p,size_t capacity,const char* cubin){
        using hetero::Resource;
        State::need(p.snapshot&&p.gpu_admitted&&p.admitted.valid()&&capacity&&capacity<=64&&cubin,"transform admission");
        auto s=std::make_shared<State>();s->capacity=capacity;
        s->in_cap=capacity*(80+8192);s->out_cap=capacity*(12+4096);s->off_cap=capacity*8;
        s->pinned=s->in_cap+s->out_cap+s->off_cap;
        State::need(s->pinned<=p.admitted[Resource::pinned_bytes]&&s->pinned<=p.admitted[Resource::device_bytes]&&p.admitted[Resource::task_slots]&&p.admitted[Resource::event_slots],"transform allocation bound");
        std::ifstream file(cubin,std::ios::binary|std::ios::ate);State::need(bool(file),"cubin open");auto length=file.tellg();State::need(length>0&&length<=32*1024*1024,"cubin size");std::vector<char> code(static_cast<size_t>(length));file.seekg(0);file.read(code.data(),length);State::need(bool(file),"cubin read");
        State::check(s->a.init(0),"init");int d,maj,min;State::check(s->a.dev(&d,0),"device");State::check(s->a.attr(&maj,75,d),"major");State::check(s->a.attr(&min,76,d),"minor");State::need(maj==7&&min==0,"SM70");
        State::check(s->a.ctx_create(&s->ctx,0,d),"context");State::check(s->a.load(&s->module,code.data()),"module");State::check(s->a.function(&s->fn,s->module,"r5_sparse_reconstruct"),"symbol");
        int local=0,shared=0,threads=0,binary=0;State::check(s->a.fn_attr(&local,3,s->fn),"local");State::check(s->a.fn_attr(&shared,1,s->fn),"shared");State::check(s->a.fn_attr(&threads,0,s->fn),"threads");State::check(s->a.fn_attr(&binary,6,s->fn),"binary");
        State::need(local>=0&&shared>=0&&threads>=64&&binary==70,"kernel attributes");
        s->scratch=capacity*(size_t(local)*64+size_t(shared));s->device=s->pinned+s->scratch;
        State::need(s->scratch<=p.admitted[Resource::scratch_bytes]&&s->device<=p.admitted[Resource::device_bytes],"kernel scratch budget");
        State::check(s->a.alloc(&s->in,s->in_cap),"input allocation");State::check(s->a.alloc(&s->out,s->out_cap),"output allocation");State::check(s->a.alloc(&s->offsets,s->off_cap),"offset allocation");
        State::check(s->a.pin(&s->pin,s->pinned,0),"pinned");State::check(s->a.stream_create(&s->stream,1),"stream");State::check(s->a.event_create(&s->event,2),"event");s_=std::move(s);
    }
    Batch(const Batch&)=delete;Batch& operator=(const Batch&)=delete;~Batch(){if(s_)s_->close();}
    size_t device_bytes()const{return s_->device;}size_t pinned_bytes()const{return s_->pinned;}size_t scratch_bytes()const{return s_->scratch;}
    std::unique_ptr<hetero::CompletionEvent> submit(const hetero::Operation& op,std::span<const Block> blocks,std::span<Result> results){
        auto s=s_;State::need(s->owner==std::this_thread::get_id()&&!s->terminal&&!s->busy&&!blocks.empty()&&blocks.size()<=s->capacity&&results.size()==blocks.size(),"batch extent");
        auto* pin=static_cast<uint8_t*>(s->pin);auto* offsets=reinterpret_cast<unsigned*>(pin+s->in_cap+s->out_cap);
        size_t ni=0,no=0;std::vector<unsigned> pixels,ids;
        for(size_t i=0;i<blocks.size();++i){
            auto& b=blocks[i];unsigned n=b.coeff.tx_size,p=n*n,t=std::min(n,32u);std::array<int32_t,1024> dense{};
            State::need((n==16||n==32||n==64)&&b.qindex>0&&b.qindex<=255&&b.source.size()==p&&b.prediction.size()==p&&gav1_coeff_unpack(&b.coeff,dense.data(),t*t)==GAV1_OK,"sparse block");
            State::need(std::find(ids.begin(),ids.end(),b.ordinal)==ids.end(),"duplicate ordinal");ids.push_back(b.ordinal);pixels.push_back(p);
            offsets[2*i]=ni;offsets[2*i+1]=no;std::array<int32_t,20> h{};h[0]=n;h[1]=b.qindex;std::memcpy(&h[2],&b.ordinal,4);h[3]=b.coeff.eob;for(unsigned k=0;k<16;++k)h[4+k]=b.coeff.scan[k];
            std::memcpy(pin+ni,h.data(),80);std::memcpy(pin+ni+80,b.source.data(),p);std::memcpy(pin+ni+80+p,b.prediction.data(),p);ni+=80+2*p;no+=12+p;
        }
        unsigned count=blocks.size();
        return std::make_unique<hetero::CudaCompletion>(op,[s,pin,offsets,ni,no,count]{
            s->busy=true;
            State::check(s->a.h2d(s->in,pin,ni,s->stream),"input H2D");State::check(s->a.h2d(s->offsets,offsets,count*8,s->stream),"offset H2D");
            State::check(s->a.memset(s->out,0,no,s->stream),"output init");unsigned n=count;V args[]{&s->in,&s->out,&s->offsets,&n};
            State::check(s->a.launch(s->fn,count,1,1,64,1,1,0,s->stream,args,nullptr),"mixed batch launch");
            State::check(s->a.d2h(pin+s->in_cap,s->out,no,s->stream),"output D2H");State::check(s->a.record(s->event,s->stream),"event");
        },[s,pin,offsets,pixels=std::move(pixels),ids=std::move(ids),results]{
            int rc=s->a.query(s->event);if(rc==600)return false;State::check(rc,"query");
            std::vector<Result> tmp(results.size());
            for(size_t i=0;i<tmp.size();++i){auto* q=pin+s->in_cap+offsets[2*i+1];auto& r=tmp[i];std::memcpy(&r.ordinal,q,4);std::memcpy(&r.status,q+4,4);std::memcpy(&r.sse,q+8,4);State::need(r.ordinal==ids[i],"output ordinal");
                if(!r.status){State::need(r.sse>=0&&uint32_t(r.sse)<=pixels[i]*65025,"SSE bound");r.recon.assign(q+12,q+12+pixels[i]);}
                else State::need(r.sse==-1,"invalid arithmetic output");
            }
            for(size_t i=0;i<tmp.size();++i)results[i]=std::move(tmp[i]);
            s->busy=false;return true;
        },[s]{return s->close();});
    }
    bool close(){State::need(!s_->busy,"batch active");return s_->close();}
};
}
