// B05 resident fixed-profile candidate provider. Reuses B04 wire/arithmetics
// and neutral CompletionEvent/CreditLedger. No scheduler or reference owner.
#include "sparse_wire.hpp"
#include "hetero/cuda_driver.hpp"
#include "hetero/cuda_completion.hpp"
#include <chrono>
#include <fstream>
#include <iostream>
#include <thread>
using namespace hetero;
using namespace gav1::r5::tx;
namespace {
using U=uint32_t;using D=uint64_t;using V=void*;
constexpr size_t frame=368640,cap=48,ic=cap*(80+8192),oc=cap*(12+4096+72+8),xc=cap*8,dc=cap*32;
constexpr size_t pinned=oc+xc+dc;
constexpr uint64_t device_cap=64*1024*1024,scratch_cap=32*1024*1024;
struct Desc{int n,q,ordinal,plane,x,y,dx16,dy16;};
static_assert(sizeof(Desc)==32);
struct Request{U n,qindex,ordinal;const uint8_t* source;const uint8_t* prediction;};
struct Response{gav1_sparse_coeff coeff;U ordinal,status;int32_t sse;uint8_t* recon;size_t capacity;};
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
void ck(int r,const char* m){if(r)throw std::runtime_error(std::string(m)+":"+std::to_string(r));}
U hash(std::span<const uint8_t> a){U h=2166136261u;for(auto x:a)h=(h^x)*16777619u;return h;}
struct State{
 CudaDriver a;int(*current)(V*){};V ctx{},mod{},prepare{},project{},recon{},stream{},event{},pin{};
 D src{},ref{},in{},out{},offsets{},desc{};std::unique_ptr<CreditLedger> ledger;
 std::thread::id owner=std::this_thread::get_id();bool failed{},closed{},safe{};
 uint64_t scratch{},device{},waves{},items{},h2d{},d2h{},launches{},proofs{};
 void usable(){V c{};need(owner==std::this_thread::get_id()&&!closed&&!failed,"terminal or foreign provider");ck(current(&c),"current");need(c==ctx,"context identity");}
 void start(const char* cubin,const uint8_t* s,const uint8_t* r){
    need(cubin&&s&&r,"resident binding");std::ifstream f(cubin,std::ios::binary|std::ios::ate);
    need(bool(f),"cubin open");auto n=f.tellg();need(n>0&&n<=16*1024*1024,"cubin extent");
    std::vector<char> code(static_cast<size_t>(n));f.seekg(0);f.read(code.data(),n);need(bool(f),"cubin read");
    a.bind(current,"cuCtxGetCurrent");ck(a.init(0),"init");int dev,maj,min;ck(a.dev(&dev,0),"device");ck(a.attr(&maj,75,dev),"major");ck(a.attr(&min,76,dev),"minor");need(maj==7&&min==0,"SM70");
    ck(a.ctx_create(&ctx,0,dev),"context");ck(a.load(&mod,code.data()),"module");
    auto bind=[&](V& fn,const char* name,int threads){
        ck(a.function(&fn,mod,name),"function");int local,shared,maximum,binary;ck(a.fn_attr(&local,3,fn),"local");ck(a.fn_attr(&shared,1,fn),"shared");ck(a.fn_attr(&maximum,0,fn),"threads");ck(a.fn_attr(&binary,6,fn),"binary");
        need(local>=0&&shared>=0&&maximum>=threads&&binary==70,"kernel scope");scratch=std::max(scratch,cap*(uint64_t(local)*threads+uint64_t(shared)));
    };
    bind(prepare,"r5_resident_prepare",128);bind(project,"r5_sparse_project",512);bind(recon,"r5_sparse_reconstruct",64);
    device=2*frame+ic+oc+xc+dc+scratch;need(scratch<=scratch_cap&&device<=device_cap&&pinned<=8*1024*1024,"aggregate resource cap");
    for(auto [p,b]:std::array<std::pair<D*,size_t>,6>{{{&src,frame},{&ref,frame},{&in,ic},{&out,oc},{&offsets,xc},{&desc,dc}}})ck(a.alloc(p,b),"allocation");
    ck(a.pin(&pin,pinned,0),"pinned");ck(a.stream_create(&stream,1),"stream");ck(a.event_create(&event,2),"event");
    ck(a.upload(src,s,frame),"source H2D");ck(a.upload(ref,r,frame),"reference H2D");h2d=2*frame;
    Credits c{};c[Resource::host_bytes]=8*1024*1024-pinned;c[Resource::pinned_bytes]=8*1024*1024-pinned;c[Resource::device_bytes]=device_cap-device;
    c[Resource::task_slots]=c[Resource::event_slots]=1;ledger=std::make_unique<CreditLedger>(c);
 }
 bool close()noexcept{
    if(owner!=std::this_thread::get_id())return false;
    if(closed)return safe;
    closed=true;if(!ctx){safe=true;return true;}
    V c{};bool ok=current&&current(&c)==0&&c==ctx&&a.ctx_sync()==0;
    if(ok){auto pass=[&](int x){if(x)ok=false;};if(event)pass(a.event_destroy(event));if(stream)pass(a.stream_destroy(stream));for(auto p:{src,ref,in,out,offsets,desc})if(p)pass(a.free(p));if(pin)pass(a.unpin(pin));if(mod)pass(a.unload(mod));}
    safe=a.ctx_destroy(ctx)==0&&ok;ctx=nullptr;return safe;
 }
 ~State(){close();}
};
}
extern "C" int r5_resident_open(const char* cubin,const uint8_t* source,const uint8_t* ref,size_t n,void** handle){
 try{need(handle&&!*handle&&n==frame,"open extent");auto s=std::make_unique<State>();s->start(cubin,source,ref);*handle=s.release();return 0;}catch(const std::exception& e){std::cerr<<"resident open "<<e.what()<<"\n";return 1;}
}
extern "C" int r5_resident_run(void* handle,const Request* req,const Desc* d,Response* result,size_t count){
 if(!handle||!req||!d||!result||!count||count>cap)return 1;
 auto& s=*static_cast<State*>(handle);std::optional<Ticket> ticket;
 try{
    s.usable();std::array<Block,cap> blocks{};std::array<Result,cap> results{};std::array<gav1_sparse_coeff,cap> proposed{};
    for(size_t i=0;i<count;++i){
        auto& v=d[i];auto& a=req[i];int scale=v.plane?2:1;
        need((v.n==16||v.n==32||v.n==64)&&v.q==208&&v.ordinal==int(i)&&v.plane>=0&&v.plane<3&&v.x>=0&&v.y>=0&&v.x+v.n<=640/scale&&v.y+v.n<=384/scale&&v.dx16>=-256&&v.dx16<=256&&v.dy16>=-256&&v.dy16<=256,"descriptor extent");
        need(a.n==U(v.n)&&a.qindex==U(v.q)&&a.ordinal==i&&a.source&&a.prediction&&result[i].recon&&result[i].capacity>=a.n*a.n,"request binding");
        auto& b=blocks[i];b.coeff.tx_size=a.n;b.qindex=a.qindex;b.ordinal=a.ordinal;b.source={a.source,a.n*a.n};b.prediction={a.prediction,a.n*a.n};results[i].recon.reserve(a.n*a.n);
    }
    auto w=plan_sparse({blocks.data(),count},cap);
    auto* p=static_cast<uint8_t*>(s.pin);auto* offsets=reinterpret_cast<U*>(p+oc);auto* desc=reinterpret_cast<Desc*>(p+oc+xc);
    std::copy_n(w.offsets.begin(),2*count,offsets);std::copy_n(d,count,desc);
    U n=count,tail=w.output_bytes,hash_tail=tail+72*n,total=hash_tail+8*n;
    need(total<=oc&&w.input_bytes<=ic,"wire cap");
    Credits c{};c[Resource::task_slots]=c[Resource::event_slots]=1;c[Resource::host_bytes]=w.output_bytes+count*sizeof(gav1_sparse_coeff);
    auto op=s.ledger->operation(s.waves+1);ticket=s.ledger->admit(c,op);need(bool(ticket),"wave admission");
    CudaCompletion event(op,[&]{
        ck(s.a.h2d(s.offsets,offsets,count*8,s.stream),"offsets");ck(s.a.h2d(s.desc,desc,count*sizeof(Desc),s.stream),"descriptors");
        ck(s.a.memset(s.out,0,total,s.stream),"output init");
        V a[]{&s.src,&s.ref,&s.desc,&s.offsets,&s.in,&s.out,&n,&hash_tail};
        ck(s.a.launch(s.prepare,n,1,1,128,1,1,0,s.stream,a,nullptr),"resident prepare");
        V b[]{&s.in,&s.out,&s.offsets,&n,&tail};ck(s.a.launch(s.project,n,1,1,512,1,1,0,s.stream,b,nullptr),"projection");
        V z[]{&s.in,&s.out,&s.offsets,&n};ck(s.a.launch(s.recon,n,1,1,64,1,1,0,s.stream,z,nullptr),"reconstruct");
        ck(s.a.d2h(p,s.out,total,s.stream),"finalist D2H");ck(s.a.record(s.event,s.stream),"event");
    },[&]{int rc=s.a.query(s.event);if(rc==600)return false;ck(rc,"query");return true;},[&]{s.failed=true;return s.a.ctx_sync()==0;});
    auto end=std::chrono::steady_clock::now()+std::chrono::seconds(20);
    for(;;){if(auto proof=event.proof()){s.ledger->complete(*ticket,*proof);ticket.reset();break;}need(event.poll()!=EventStatus::failed&&std::chrono::steady_clock::now()<end,"wave proof");std::this_thread::yield();}
    // Validate whole result before exposing any candidate.
    for(size_t i=0;i<count;++i){
        U sh,ph;std::memcpy(&sh,p+hash_tail+8*i,4);std::memcpy(&ph,p+hash_tail+8*i+4,4);
        need(sh==hash(blocks[i].source)&&ph==hash(blocks[i].prediction),"actual resident input hash");
        auto* a=p+tail+72*i;U id,eob;std::memcpy(&id,a,4);std::memcpy(&eob,a+4,4);need(id==i&&eob<=16,"proposal identity");
        auto& q=proposed[i];q.tx_size=req[i].n;q.eob=eob;
        for(unsigned k=0;k<16;++k){int v;std::memcpy(&v,a+8+4*k,4);need(v>=-(k?63:1023)&&v<=(k?63:1023),"projection range");q.scan[k]=v;}
        std::array<int32_t,1024> dense{};auto n=std::min<unsigned>(q.tx_size,32);need(gav1_coeff_unpack(&q,dense.data(),n*n)==GAV1_OK,"canonical proposal");
    }
    unpack_sparse_into(w,{p,w.output_bytes},{results.data(),count});
    for(size_t i=0;i<count;++i){auto& a=results[i];auto& b=result[i];b.coeff=proposed[i];b.ordinal=a.ordinal;b.status=a.status;b.sse=a.sse;if(!a.status)std::copy(a.recon.begin(),a.recon.end(),b.recon);}
    ++s.waves;s.items+=count;s.launches+=3;++s.proofs;s.h2d+=count*(8+sizeof(Desc));s.d2h+=total;return 0;
 }catch(const std::exception& e){if(ticket){try{s.ledger->quarantine(*ticket);}catch(...){}}s.failed=true;std::cerr<<"resident run "<<e.what()<<"\n";return 2;}
}
extern "C" int r5_resident_close(void* handle,uint64_t* stats,size_t count){
 if(!handle||!stats||count!=10)return 1;
 auto s=std::unique_ptr<State>(static_cast<State*>(handle));
 bool ok=s->close()&&s->ledger&&!s->ledger->live();
 std::array<uint64_t,10> v{s->waves,s->items,s->h2d,s->d2h,s->launches,s->proofs,s->device,pinned,s->scratch,uint64_t(ok)};
 std::copy(v.begin(),v.end(),stats);return ok?0:2;
}
