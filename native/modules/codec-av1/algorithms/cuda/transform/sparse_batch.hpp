#pragma once
#include "sparse_wire.hpp"
#include "hetero/cuda_driver.hpp"
#include "hetero/cuda_completion.hpp"
#include <array>
#include <cstring>
#include <fstream>
#include <memory>
#include <span>
#include <vector>
namespace gav1::r5::tx {
class Batch {
    using D=uint64_t;using V=void*;
    struct State {
        hetero::CudaDriver a;int(*current)(V*){};V ctx{},module{},fn{},project{},stream{},event{},pin{};D in{},out{},offsets{};
        size_t capacity{},in_cap{},out_cap{},off_cap{},device{},pinned{},scratch{};
        hetero::Credits work_caps{};bool forward{},busy{},terminal{},safe{};std::thread::id owner=std::this_thread::get_id();
        static void need(bool b,const char* msg){if(!b)throw std::logic_error(msg);}
        static void check(int rc,const char* msg){if(rc)throw std::runtime_error(std::string(msg)+":"+std::to_string(rc));}
        void usable()const{need(owner==std::this_thread::get_id()&&!terminal,"batch owner terminal");V c{};check(current(&c),"current context");need(c==ctx,"wrong context");}
        bool close()noexcept{
            if(owner!=std::this_thread::get_id())return false;
            if(terminal)return safe;
            terminal=true;if(!ctx){safe=true;return true;}
            V c{};bool ok=current&&current(&c)==0&&c==ctx&&a.ctx_sync()==0;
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
    Batch(const hetero::ResourceProfile& p,size_t capacity,const char* cubin,bool forward=false){
        using hetero::Resource;
        State::need(p.snapshot&&p.gpu_admitted&&p.admitted.valid()&&capacity&&capacity<=64&&cubin,"transform admission");
        auto s=std::make_shared<State>();s->capacity=capacity;s->forward=forward;s->a.bind(s->current,"cuCtxGetCurrent");
        s->in_cap=capacity*(80+8192);s->out_cap=capacity*(12+4096+(forward?72:0));s->off_cap=capacity*8;
        s->pinned=s->in_cap+s->out_cap+s->off_cap;
        State::need(s->pinned<=p.admitted[Resource::host_bytes]&&s->pinned<=p.admitted[Resource::pinned_bytes]&&s->pinned<=p.admitted[Resource::device_bytes]&&p.admitted[Resource::task_slots]&&p.admitted[Resource::event_slots],"transform allocation bound");
        std::ifstream file(cubin,std::ios::binary|std::ios::ate);State::need(bool(file),"cubin open");auto length=file.tellg();State::need(length>0&&length<=32*1024*1024&&uint64_t(length)<=p.admitted[Resource::host_bytes]-s->pinned,"cubin size/host budget");std::vector<char> code(static_cast<size_t>(length));file.seekg(0);file.read(code.data(),length);State::need(bool(file),"cubin read");
        State::check(s->a.init(0),"init");int d,maj,min;State::check(s->a.dev(&d,0),"device");State::check(s->a.attr(&maj,75,d),"major");State::check(s->a.attr(&min,76,d),"minor");State::need(maj==7&&min==0,"SM70");
        State::check(s->a.ctx_create(&s->ctx,0,d),"context");State::check(s->a.load(&s->module,code.data()),"module");State::check(s->a.function(&s->fn,s->module,"r5_sparse_reconstruct"),"symbol");
        int local=0,shared=0,threads=0,binary=0;State::check(s->a.fn_attr(&local,3,s->fn),"local");State::check(s->a.fn_attr(&shared,1,s->fn),"shared");State::check(s->a.fn_attr(&threads,0,s->fn),"threads");State::check(s->a.fn_attr(&binary,6,s->fn),"binary");
        State::need(local>=0&&shared>=0&&threads>=64&&binary==70,"kernel attributes");
        s->scratch=capacity*(size_t(local)*64+size_t(shared));
        if(forward){
            State::check(s->a.function(&s->project,s->module,"r5_sparse_project"),"project symbol");
            State::check(s->a.fn_attr(&local,3,s->project),"project local");State::check(s->a.fn_attr(&shared,1,s->project),"project shared");State::check(s->a.fn_attr(&threads,0,s->project),"project threads");State::check(s->a.fn_attr(&binary,6,s->project),"project binary");
            State::need(local>=0&&shared>=0&&threads>=512&&binary==70,"project attributes");
            s->scratch=std::max(s->scratch,capacity*(size_t(local)*512+size_t(shared)));
        }
        s->device=s->pinned+s->scratch;
        State::need(s->scratch<=p.admitted[Resource::scratch_bytes]&&s->device<=p.admitted[Resource::device_bytes],"kernel scratch budget");
        State::check(s->a.alloc(&s->in,s->in_cap),"input allocation");State::check(s->a.alloc(&s->out,s->out_cap),"output allocation");State::check(s->a.alloc(&s->offsets,s->off_cap),"offset allocation");
        s->work_caps=p.admitted;s->work_caps[Resource::device_bytes]-=s->device;s->work_caps[Resource::host_bytes]-=s->pinned;s->work_caps[Resource::pinned_bytes]-=s->pinned;s->work_caps[Resource::scratch_bytes]=std::min(s->work_caps[Resource::scratch_bytes]-s->scratch,s->work_caps[Resource::device_bytes]);s->work_caps[Resource::task_slots]=s->work_caps[Resource::event_slots]=1;
        State::check(s->a.pin(&s->pin,s->pinned,0),"pinned");State::check(s->a.stream_create(&s->stream,1),"stream");State::check(s->a.event_create(&s->event,2),"event");s_=std::move(s);
    }
    Batch(const Batch&)=delete;Batch& operator=(const Batch&)=delete;~Batch(){if(s_)s_->close();}
    size_t device_bytes()const{return s_->device;}size_t pinned_bytes()const{return s_->pinned;}size_t scratch_bytes()const{return s_->scratch;}
    hetero::Credits work_credits()const{s_->usable();return s_->work_caps;}
    std::unique_ptr<hetero::CompletionEvent> submit(const hetero::Operation& op,std::span<const Block> blocks,std::span<Result> results,std::span<gav1_sparse_coeff> proposals={}){
        auto s=s_;s->usable();State::need(!s->busy&&!blocks.empty()&&blocks.size()<=s->capacity&&results.size()==blocks.size()&&(proposals.empty()||(s->forward&&proposals.size()==blocks.size())),"batch extent");
        auto* pin=static_cast<uint8_t*>(s->pin);auto* offsets=reinterpret_cast<unsigned*>(pin+s->in_cap+s->out_cap);
        auto wire=pack_sparse_into(blocks,s->capacity,{pin,s->in_cap},{offsets,s->off_cap/sizeof(unsigned)});
        size_t ni=wire.input_bytes,no=wire.output_bytes+(proposals.empty()?0:72*wire.count);
        if(!proposals.empty())for(auto& b:blocks)State::need(b.coeff.eob==0,"projection requires zero input coefficients");
        State::need(no<=s->out_cap,"output bound");
        // Caller owns result storage; require it to be reserved before admission.
        for(size_t i=0;i<results.size();++i)State::need(results[i].recon.capacity()>=wire.pixels[i],"result capacity");
        unsigned count=blocks.size();
        return std::make_unique<hetero::CudaCompletion>(op,[s,pin,offsets,ni,no,count,wire,proposals]{
            s->busy=true;
            State::check(s->a.h2d(s->in,pin,ni,s->stream),"input H2D");State::check(s->a.h2d(s->offsets,offsets,count*8,s->stream),"offset H2D");
            State::check(s->a.memset(s->out,0,no,s->stream),"output init");unsigned n=count;V args[]{&s->in,&s->out,&s->offsets,&n};
            if(!proposals.empty()){
                unsigned tail=wire.output_bytes;V pa[]{&s->in,&s->out,&s->offsets,&n,&tail};
                State::check(s->a.launch(s->project,count,1,1,512,1,1,0,s->stream,pa,nullptr),"projection launch");
            }
            State::check(s->a.launch(s->fn,count,1,1,64,1,1,0,s->stream,args,nullptr),"mixed batch launch");
            State::check(s->a.d2h(pin+s->in_cap,s->out,no,s->stream),"output D2H");State::check(s->a.record(s->event,s->stream),"event");
        },[s,pin,wire,results,proposals]{
            s->usable();int rc=s->a.query(s->event);if(rc==600)return false;State::check(rc,"query");
            std::array<gav1_sparse_coeff,64> coeffs{};
            for(size_t i=0;i<proposals.size();++i){
                auto* q=pin+s->in_cap+wire.output_bytes+72*i;uint32_t id,eob;
                std::memcpy(&id,q,4);std::memcpy(&eob,q+4,4);State::need(id==wire.ids[i]&&eob<=16,"proposal header");
                auto& c=coeffs[i];auto pixels=wire.pixels[i];c.tx_size=pixels==256?16:pixels==1024?32:64;c.eob=eob;
                for(unsigned k=0;k<16;++k){int v;std::memcpy(&v,q+8+4*k,4);int cap=k?63:1023;State::need(v>=-cap&&v<=cap,"proposal coefficient");c.scan[k]=v;}
                std::array<int32_t,1024> dense{};auto n=std::min<unsigned>(c.tx_size,32);State::need(gav1_coeff_unpack(&c,dense.data(),n*n)==GAV1_OK,"proposal canonical");
            }
            unpack_sparse_into(wire,{pin+s->in_cap,wire.output_bytes},results);
            std::copy_n(coeffs.begin(),proposals.size(),proposals.begin());s->busy=false;return true;
        },[s]{return s->close();});
    }
    bool close(){State::need(s_->owner==std::this_thread::get_id(),"batch owner");if(s_->terminal)return s_->safe;State::need(!s_->busy,"batch active");return s_->close();}
};
}
