#include "gav1/inverse_physical.hpp"
#include "gav1/compact_inverse_wire.hpp"
#include "hetero/cuda_driver.hpp"
#include "hetero/cuda_backing_slots.hpp"
#include "hetero/cuda_completion.hpp"
#include "hetero/generated_execution.hpp"
#include "hetero/optimization.hpp"
#include <algorithm>
#include <chrono>
#include <cstring>
#include <fstream>
#include <sched.h>
#include <stdexcept>
#include <thread>
#include <string>
#include <map>
namespace gav1 {
using namespace hetero;
namespace {
constexpr uint64_t reference_cap=1920ULL*1088*3/2;
constexpr uint64_t mib=1024ULL*1024,control=192*mib,host_cap=256*mib,device_cap=64*mib,pinned_cap=16*mib;
static_assert(sizeof(int)==4);
void need(bool b,const char* s){if(!b)throw std::runtime_error(s);}
void check(int rc,const char* s){if(rc)throw std::runtime_error(std::string(s)+":"+std::to_string(rc));}
struct Done final:CompletionEvent{
    explicit Done(const Operation& o):CompletionEvent(o){}
    EventStatus poll()override{return EventStatus::complete;}
    bool quiesce()noexcept override{return true;}
};
using Inverse=int(*)(const int*,int*,unsigned,int);
}
struct InversePhysicalSession::Impl {
    CudaDriver api;
    const std::thread::id owner=std::this_thread::get_id();
    HostSnapshot host;
    ResourceProfile profile;
    const InverseAudit audit;
    const InversePlacement placement;
    const bool compact,persistent,projected,fused,shared_input,resident_ref,coordinate_ref;
    std::array<unsigned,3> ref_base{},ref_stride{},ref_rows{};
    std::vector<unsigned char> reference;
    std::map<std::string,std::pair<unsigned,unsigned>> reference_index;
    bool reference_ready{};
    const unsigned batch_limit;
    bool narrow()const{return projected||fused;}
    void* projector{};
    std::unique_ptr<CudaBackingSlots> backing;
    void backing_stats(){
        if(!backing)return;
        const auto b=backing->stats();
        counters.backing_allocations=b.allocations;
        counters.backing_frees=b.frees;
        counters.backing_reuses=b.reuses;
        counters.backing_leases=b.leases;
        counters.backing_retirements=b.retirements;
        counters.backing_reserved_device=b.reserved_device;
        counters.backing_reserved_pinned=b.reserved_pinned;
        counters.backing_peak_device=b.peak_device;
        counters.backing_peak_pinned=b.peak_pinned;
        counters.backing_live_device=b.allocated_device;
        counters.backing_live_pinned=b.allocated_pinned;
        counters.backing_quarantined=b.quarantined;
    }
    Id gpu_impl()const{return coordinate_ref?7317:resident_ref?7316:shared_input?7314:fused?7313:compact?7304:7301;}
    Id cpu_impl()const{return compact?7305:7303;}
    void *ctx{},*module{},*kernel{},*stream{},*event{},*cpu_library{};
    Inverse oracle{};
    int cpu{},major{},minor{},sms{},warp{},threads{},local{},shared{};
    bool poisoned{},closed{},close_ok=true,active{},fault_launched{};
    uint64_t next=1;
    InverseRouteStats counters;
    Impl(const char* cubin,const char* cpu_path,const HostSnapshot& h,const ResourceProfile& p,InverseAudit a,InversePlacement policy,InverseWire wire,InverseBacking mode,unsigned max_blocks):host(h),profile(p),audit(a),placement(policy),compact(wire!=InverseWire::legacy),persistent(mode==InverseBacking::persistent),projected(wire==InverseWire::resident_projection),fused(wire==InverseWire::sm70_fused_projection||wire==InverseWire::sm70_shared_projection||(wire==InverseWire::sm70_reference_projection||wire==InverseWire::sm70_coordinate_projection)),shared_input(wire==InverseWire::sm70_shared_projection||(wire==InverseWire::sm70_reference_projection||wire==InverseWire::sm70_coordinate_projection)),resident_ref((wire==InverseWire::sm70_reference_projection||wire==InverseWire::sm70_coordinate_projection)),coordinate_ref(wire==InverseWire::sm70_coordinate_projection),batch_limit(max_blocks){
        need(batch_limit==inverse_batch_limit||(fused&&persistent&&(batch_limit==2*inverse_batch_limit||batch_limit==inverse_group_limit)),"actual batch admission");
        need(mode==InverseBacking::per_batch||mode==InverseBacking::persistent,"backing mode");
        need(wire==InverseWire::legacy||wire==InverseWire::compact||wire==InverseWire::resident_projection||fused,"inverse wire policy");
        need(!narrow()||(persistent&&placement==InversePlacement::gpu_first&&audit==InverseAudit::full),"projection qualification scope");
        need(profile.cpu_ids.size()==1&&profile.admitted[Resource::host_bytes]==host_cap&&!profile.gpu_admitted,"actual owner host authority");
        cpu=profile.cpu_ids.front();need(sched_getcpu()==cpu,"actual owner affinity");
        profile.gpu_admitted=true;profile.admitted[Resource::device_bytes]=device_cap;
        profile.admitted[Resource::scratch_bytes]=32*mib;profile.admitted[Resource::pinned_bytes]=pinned_cap;
        try{
            cpu_library=dlopen(cpu_path,RTLD_NOW|RTLD_LOCAL);need(cpu_library,"CPU oracle library");
            oracle=reinterpret_cast<Inverse>(dlsym(cpu_library,"inverse_native_on_cpu"));need(oracle,"CPU oracle symbol");
            std::ifstream f(cubin,std::ios::binary|std::ios::ate);need(bool(f),"inverse cubin");
            auto n=f.tellg();need(n>0&&n<16*1024*1024,"cubin size");
            std::vector<char> bytes(static_cast<size_t>(n));f.seekg(0);f.read(bytes.data(),n);need(bool(f),"cubin read");
            check(api.init(0),"init");int dev=0;check(api.dev(&dev,0),"device");
            for(auto pair:{std::pair{75,&major},std::pair{76,&minor},std::pair{16,&sms},std::pair{10,&warp},std::pair{1,&threads}})
                check(api.attr(pair.second,pair.first,dev),"hardware attribute");
            need(major==7&&minor==0&&sms>0&&warp==32&&threads>=64,"qualified V100 inverse hardware");
            check(api.ctx_create(&ctx,0,dev),"context");
            check(api.load(&module,bytes.data()),"inverse module");
            check(api.function(&kernel,module,resident_ref?"inverse_sm70_reference":shared_input?"inverse_sm70_shared":fused?"inverse_sm70_fused":compact?"inverse_blocks_compact":"inverse_blocks"),"inverse symbol");
            if(projected){
                check(api.function(&projector,module,"inverse_project"),"projection symbol");
                int pl=0,ps=0,pt=0;
                check(api.fn_attr(&pl,3,projector),"projection local");check(api.fn_attr(&ps,1,projector),"projection shared");
                check(api.fn_attr(&pt,0,projector),"projection threads");
                need(pl==0&&ps<=49152&&pt>=64,"projection resource admission");
            }
            check(api.fn_attr(&local,3,kernel),"local bytes");check(api.fn_attr(&shared,1,kernel),"shared bytes");
            need(local>=0&&shared>0&&shared<=49152,"actual inverse scratch");
            counters.scratch_per_block=uint64_t(local)*64;
            check(api.stream_create(&stream,1),"stream");check(api.event_create(&event,2),"event");
            if(persistent){
                const uint64_t ib=batch_limit*(resident_ref?sizeof(ResidentInverseInput)+2048:shared_input?sizeof(SharedInverseInput)+6144:compact?sizeof(CompactInverseInput):inverse_input_ints*sizeof(int));
                const uint64_t ob=batch_limit*(compact?sizeof(CompactInverseOutput):inverse_output_ints*sizeof(int));
                const auto result_bytes=narrow()?batch_limit*sizeof(ProjectedInverseOutput):ob;
                std::vector<BackingSlotSpec> specs{{Location::pinned,ib},{Location::pinned,result_bytes},{Location::device,ib},{Location::device,result_bytes}};
                if(projected)specs.push_back({Location::device,ob});
                if(resident_ref){specs.push_back({Location::device,reference_cap});specs.push_back({Location::pinned,reference_cap});}
                backing=std::make_unique<CudaBackingSlots>(api,profile,specs,control,counters.scratch_per_block*batch_limit);
                backing_stats();
            }
        }catch(...){poisoned=true;close();throw;}
    }
    ~Impl(){close();}
    bool sync()noexcept{return ctx&&owner==std::this_thread::get_id()&&api.ctx_sync()==0;}
    bool close()noexcept{
        if(closed)return close_ok;
        if(owner!=std::this_thread::get_id())return false;
        bool ok=true;
        if(ctx)ok=api.ctx_sync()==0&&ok;
        if(backing){ok=backing->close(ok,poisoned)&&ok;backing_stats();}
        if(event){ok=api.event_destroy(event)==0&&ok;event=nullptr;}
        if(stream){ok=api.stream_destroy(stream)==0&&ok;stream=nullptr;}
        if(module){ok=api.unload(module)==0&&ok;module=nullptr;}
        if(ctx){ok=api.ctx_destroy(ctx)==0&&ok;ctx=nullptr;}
        if(cpu_library){ok=dlclose(cpu_library)==0&&ok;cpu_library=nullptr;oracle=nullptr;}
        closed=true;close_ok=ok;if(!ok)poisoned=true;return close_ok;
    }
    static CompactInverseInput pack_input(const int* a){
        CompactInverseInput x{};x.size=a[0];x.qindex=a[1];x.identity=a[2];
        const int n=x.size,tw=std::min(n,32);
        for(int i=0;i<tw*tw;++i)x.coeff[i]=static_cast<short>(a[3+i]);
        for(int i=0;i<n*n;++i)x.prediction[i]=static_cast<unsigned char>(a[1027+i]);
        return x;
    }
    static void unpack_input(const CompactInverseInput& x,int* a){
        need((x.size==16||x.size==32||x.size==64)&&x.qindex==208&&x.identity==0,"compact input header");
        a[0]=x.size;a[1]=x.qindex;a[2]=x.identity;
        const int tw=std::min(x.size,32);
        for(int i=0;i<tw*tw;++i)a[3+i]=x.coeff[i];
        for(int i=0;i<x.size*x.size;++i)a[1027+i]=x.prediction[i];
    }
    static CompactInverseOutput pack_output(const int* b,int n){
        CompactInverseOutput x{};x.identity=b[0];x.status=b[1];
        if(x.status)return x;
        const int tw=std::min(n,32);
        for(int i=0;i<tw*tw;++i){need(b[2+i]>=-32768&&b[2+i]<=32767,"compact CPU dequant");x.dequant[i]=static_cast<short>(b[2+i]);}
        for(int i=0;i<n*n;++i){
            need(b[1026+i]>=-16384&&b[1026+i]<=16383&&b[5122+i]>=0&&b[5122+i]<=255,"compact CPU residual/recon");
            x.residual[i]=static_cast<short>(b[1026+i]);x.recon[i]=static_cast<unsigned char>(b[5122+i]);
        }
        return x;
    }
    static void unpack_output(const CompactInverseOutput& x,int* b,int n){
        b[0]=x.identity;b[1]=x.status;
        if(x.status)return;
        const int tw=std::min(n,32);
        for(int i=0;i<tw*tw;++i)b[2+i]=x.dequant[i];
        for(int i=0;i<n*n;++i){b[1026+i]=x.residual[i];b[5122+i]=x.recon[i];}
    }
    // One immutable version, exact shape-sized coefficients, content-interned
    // prediction pool. Equal keys compare all bytes, not just a hash.
    struct PackedInput {std::vector<unsigned char> bytes;uint64_t hits{},saved{};};
    static PackedInput pack_shared(std::span<const int> input,unsigned count){
        PackedInput p;std::vector<SharedInverseInput> headers(count);
        p.bytes.reserve(count*(sizeof(SharedInverseInput)+6144));
        p.bytes.resize(count*sizeof(SharedInverseInput));
        std::map<std::string,unsigned> predictions;
        for(unsigned i=0;i<count;++i){
            auto a=input.subspan(i*inverse_input_ints,inverse_input_ints);
            const int n=a[0],tw=std::min(n,32);
            auto& h=headers[i];h.size=n;h.qindex=a[1];h.identity=a[2];
            need(p.bytes.size()%alignof(short)==0,"shared coeff alignment");
            h.coeff_offset=static_cast<unsigned>(p.bytes.size());
            p.bytes.resize(p.bytes.size()+2u*tw*tw);
            for(int j=0;j<tw*tw;++j){
                short v=static_cast<short>(a[3+j]);
                std::memcpy(p.bytes.data()+h.coeff_offset+2*j,&v,sizeof(v));
            }
            std::string pixels(n*n,'\0');
            for(int j=0;j<n*n;++j)pixels[j]=static_cast<char>(a[1027+j]);
            auto it=predictions.find(pixels);
            if(it!=predictions.end()){h.prediction_offset=it->second;++p.hits;p.saved+=pixels.size();}
            else{h.prediction_offset=static_cast<unsigned>(p.bytes.size());p.bytes.insert(p.bytes.end(),pixels.begin(),pixels.end());predictions.emplace(std::move(pixels),h.prediction_offset);}
            need(h.coeff_offset+2u*tw*tw<=p.bytes.size()&&h.prediction_offset+unsigned(n*n)<=p.bytes.size(),"shared descriptor extent");
        }
        need(p.bytes.size()<=count*(sizeof(SharedInverseInput)+6144),"shared wire bound");
        std::memcpy(p.bytes.data(),headers.data(),headers.size()*sizeof(SharedInverseInput));return p;
    }
    // Bind exactly one published, padded reference. Index only admitted
    // aligned regions; equality compares all bytes, never hash identity.
    void bind_reference(unsigned w,unsigned h,std::span<const CodecBinding> bindings){
        need(resident_ref&&!closed&&!poisoned&&!active&&owner==std::this_thread::get_id()&&reference.empty(),"reference binding scope");
        const auto start=std::chrono::steady_clock::now();
        need((w==640&&h==384)||(w==1920&&h==1080),"reference geometry");
        const unsigned ph=(h+63)/64*64;
        for(unsigned p=0;p<3;++p){
            const unsigned stride=p?w/2:w,rows=p?ph/2:ph;
            const auto role=CodecBuffer(unsigned(CodecBuffer::reference_y)+p);
            const auto it=std::find_if(bindings.begin(),bindings.end(),[&](const auto& x){return x.role==role;});
            need(it!=bindings.end()&&!it->writer&&it->input.size()==size_t(stride)*rows&&it->bytes==it->input.size(),"reference binding extent");
            const unsigned base=reference.size();reference.insert(reference.end(),it->input.begin(),it->input.end());
            ref_base[p]=base;ref_stride[p]=stride;ref_rows[p]=rows;
            if(!coordinate_ref)for(unsigned n:{16u,32u,64u})for(unsigned y=0;y+n<=rows;y+=16)for(unsigned x=0;x+n<=stride;x+=16){
                std::string key;key.reserve(n*n);
                for(unsigned j=0;j<n;++j)key.append(reinterpret_cast<const char*>(it->input.data()+(y+j)*stride+x),n);
                reference_index.try_emplace(std::move(key),base+y*stride+x,stride);
            }
        }
        need(!reference.empty()&&reference.size()<=reference_cap,"reference capacity");
        counters.reference_bytes=reference.size();
        counters.reference_bind_ns=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
    }
    PackedInput pack_reference(std::span<const int> input,unsigned count,std::span<const InverseRegion> regions){
        need(!coordinate_ref||regions.size()==count,"coordinate region count");
        need(!reference.empty(),"reference not bound");
        PackedInput p;std::vector<ResidentInverseInput> headers(count);
        p.bytes.reserve(count*(sizeof(ResidentInverseInput)+2048));p.bytes.resize(count*sizeof(ResidentInverseInput));
        for(unsigned i=0;i<count;++i){
            auto a=input.subspan(i*inverse_input_ints,inverse_input_ints);
            const int n=a[0],tw=std::min(n,32);
            auto& h=headers[i];h.size=n;h.qindex=a[1];h.identity=a[2];h.coeff_offset=p.bytes.size();
            p.bytes.resize(p.bytes.size()+2u*tw*tw);
            for(int j=0;j<tw*tw;++j){short v=static_cast<short>(a[3+j]);std::memcpy(p.bytes.data()+h.coeff_offset+2*j,&v,2);}
            if(coordinate_ref){
                const auto r=regions[i];need(r.plane<3&&r.size==unsigned(n),"reference coordinate shape");
                const auto stride=ref_stride[r.plane],rows=ref_rows[r.plane];
                need(unsigned(n)<=stride&&unsigned(n)<=rows&&r.x<=stride-unsigned(n)&&r.y<=rows-unsigned(n),"reference coordinate bounds");
                h.reference_offset=ref_base[r.plane]+r.y*stride+r.x;h.stride=stride;
                for(unsigned y=0;y<unsigned(n);++y)for(unsigned x=0;x<unsigned(n);++x)
                    need(reference[h.reference_offset+y*stride+x]==a[1027+y*n+x],"reference coordinate provenance");
            }else{
                std::string key(n*n,'\0');for(int j=0;j<n*n;++j)key[j]=static_cast<char>(a[1027+j]);
                auto it=reference_index.find(key);need(it!=reference_index.end(),"prediction not in published reference");
                h.reference_offset=it->second.first;h.stride=it->second.second;
            }
            need(uint64_t(h.reference_offset)+uint64_t(n-1)*h.stride+n<=reference.size(),"reference descriptor extent");
            ++p.hits;p.saved+=n*n;
        }
        std::memcpy(p.bytes.data(),headers.data(),headers.size()*sizeof(ResidentInverseInput));return p;
    }
    struct Backend final:DevicePlanBackend {
        struct Buffer {uint64_t bytes{};void* host{};uint64_t device{};};
        Impl& s;DataVersion in,out,mid,ref;std::span<const int> input;std::span<const unsigned char> packed;std::vector<int> staged;unsigned count;bool fault,gpu_route,packed_result,upload_ref;
        uint64_t ib()const{return s.shared_input?packed.size():count*(s.compact?sizeof(CompactInverseInput):inverse_input_ints*sizeof(int));}
        uint64_t mb()const{return count*sizeof(CompactInverseOutput);}
        uint64_t ob()const{return count*(s.narrow()?sizeof(ProjectedInverseOutput):s.compact?sizeof(CompactInverseOutput):inverse_output_ints*sizeof(int));}
        std::map<ReplicaKey,Buffer> live;
        size_t slot(ReplicaKey k)const{return k.first==ref?(k.second==2?4u:5u):k.first==mid?4u:(k.second==1?0u:2u)+(k.first==in?0u:1u);}
        uint64_t launches{},cpu_calls{},copies{},up{},down{},commits{},retired{};
        bool busy{},stopped{},aborted{},abort_ok=true;
        Backend(Impl& owner,DataVersion i,DataVersion o,std::span<const int> a,unsigned n,bool inject,bool gpu,std::span<const unsigned char> wire,bool packed_out):
            s(owner),in(i),out(o),mid{in.session,3,in.version},ref{in.session,4,in.version},input(a),packed(wire),staged(n*(packed_out?inverse_packed_output_ints:inverse_output_ints)),count(n),fault(inject),gpu_route(gpu),packed_result(packed_out),upload_ref(s.resident_ref&&!s.reference_ready){}
        ~Backend()override{if(!stopped)abort();}
        Credits prepare(const PlanRequest& req,const ExecutionPlan& plan)override{
            need(!stopped&&live.empty()&&req.profile.gpu_admitted&&plan.epochs.size()==1&&req.data.size()==(s.projected||s.resident_ref?3u:2u),"sealed inverse plan");
            Credits actual{};
            for(auto& x:plan.retirements){
                ReplicaKey k{x.version,x.storage};need(((k.first==in||k.first==out)&&(k.second==1||k.second==2))||(s.projected&&k.first==mid&&k.second==2)||(s.resident_ref&&k.first==ref&&(k.second==2||(upload_ref&&k.second==1))),"actual inverse replica identity");
                Buffer b{};b.bytes=k.first==in?ib():k.first==mid?mb():k.first==ref?s.reference.size():ob();
                auto [it,inserted]=live.emplace(k,b);need(inserted,"unique inverse replica");auto& v=it->second;
                if(s.backing){const auto lease=s.backing->acquire(slot(k),k.first,v.bytes);v.host=lease.host;v.device=lease.device;}
                else if(k.second==1){check(s.api.pin(&v.host,v.bytes,0),"pinned actual replica");++s.counters.backing_allocations;}
                else{check(s.api.alloc(&v.device,v.bytes),"device actual replica");++s.counters.backing_allocations;}
                if(k.second==1){actual[Resource::host_bytes]+=v.bytes;actual[Resource::pinned_bytes]+=v.bytes;}
                else actual[Resource::device_bytes]+=v.bytes;
            }
            need(live.size()==(s.resident_ref?5u+unsigned(upload_ref):s.projected?5u:gpu_route?4u:2u)&&actual==plan.resident,"exact inverse replica footprint");
            for(auto& x:req.data)if(!x.initial_locations.empty())need(x.initial_locations.size()==1&&((x.version==in&&x.initial_locations[0]==1)||(s.resident_ref&&x.version==ref&&x.initial_locations[0]==(upload_ref?1u:2u))),"initial inverse binding");
            if(upload_ref)std::memcpy(live.at({ref,1}).host,s.reference.data(),s.reference.size());
            if(s.shared_input){need(packed.size()==ib(),"shared packed extent");std::memcpy(live.at({in,1}).host,packed.data(),packed.size());}
            else if(s.compact){
                auto* raw=static_cast<unsigned char*>(live.at({in,1}).host);
                for(unsigned i=0;i<count;++i){auto x=pack_input(input.data()+i*inverse_input_ints);std::memcpy(raw+i*sizeof(x),&x,sizeof(x));}
            }else std::memcpy(live.at({in,1}).host,input.data(),input.size_bytes());
            return actual;
        }
        bool available(const PlanStep&)const override{return !stopped&&!busy&&!s.poisoned;}
        std::unique_ptr<CompletionEvent> submit(const PlanStep& step,const Operation& op,std::span<const DataAccess> a)override{
            need(available(step),"inverse provider not ready");
            if(s.narrow()){
                if(step.kind==StepKind::compute&&step.device==1){
                    need(step.implementation==7312&&a.size()==1&&a[0].data==out&&!a[0].write&&a[0].bytes==ob()&&launches==(s.projected?2u:1u)&&copies==2+unsigned(upload_ref)&&!commits,"actual narrow host publication");
                    const auto expand_start=std::chrono::steady_clock::now();
                    static_assert(inverse_packed_output_ints*sizeof(int)==sizeof(ProjectedInverseOutput));
                    if(packed_result){need(staged.size()*sizeof(int)==ob(),"packed result extent");std::memcpy(staged.data(),live.at({out,1}).host,ob());}
                    else{
                    std::fill(staged.begin(),staged.end(),INT32_MIN);
                    auto* raw=static_cast<const unsigned char*>(live.at({out,1}).host);
                    for(unsigned j=0;j<count;++j){ProjectedInverseOutput x;std::memcpy(&x,raw+j*sizeof(x),sizeof(x));auto* b=staged.data()+j*inverse_output_ints;b[0]=x.identity;b[1]=x.status;if(!x.status)for(int z=0;z<input[j*inverse_input_ints]*input[j*inverse_input_ints];++z)b[5122+z]=x.recon[z];}
                    }
                    s.counters.host_expand_ns+=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-expand_start).count();
                    ++commits;return std::make_unique<Done>(op);
                }
                need(step.kind==StepKind::transfer||(step.kind==StepKind::compute&&step.device==2&&((step.implementation==s.gpu_impl()&&a.size()==(s.resident_ref?3u:2u)&&a[0].data==in&&a[1].data==(s.projected?mid:out)&&(!s.resident_ref||(a[2].data==ref&&!a[2].write&&a[2].bytes==s.reference.size())))||(s.projected&&step.implementation==7311&&a.size()==3&&a[0].data==in&&a[1].data==mid&&a[2].data==out))),"projected GPU route");
            }else need(a.size()==2&&a[0].data==in&&!a[0].write&&a[0].bytes==ib()&&!a[0].offset&&a[1].data==out&&a[1].write&&a[1].bytes==ob()&&!a[1].offset,"actual inverse wire access");
            if(step.kind==StepKind::commit){
                need(step.device==1&&launches==uint64_t(gpu_route)&&cpu_calls==uint64_t(!gpu_route)&&copies==(gpu_route?2u:0u)&&!commits,"inverse normative host copy");
                if(s.compact){
                    auto* raw=static_cast<const unsigned char*>(live.at({out,1}).host);
                    for(unsigned i=0;i<count;++i){CompactInverseOutput x;std::memcpy(&x,raw+i*sizeof(x),sizeof(x));
                        unpack_output(x,staged.data()+i*inverse_output_ints,input[i*inverse_input_ints]);}
                }else std::memcpy(staged.data(),live.at({out,1}).host,staged.size()*sizeof(int));
                ++commits;
                return std::make_unique<Done>(op);
            }
            if(!gpu_route){
                need(!fault&&step.kind==StepKind::compute&&step.device==1&&step.implementation==s.cpu_impl()&&!cpu_calls,"actual inverse CPU implementation");
                auto& src=live.at({in,1});auto& dst=live.at({out,1});
                std::memset(dst.host,0,dst.bytes);
                // The qualified native oracle accepts bounded calls, not an arbitrary physical batch.
                for (std::size_t i=0;i<count;++i){
                    if(s.compact){
                        CompactInverseInput x;std::memcpy(&x,static_cast<const unsigned char*>(src.host)+i*sizeof(x),sizeof(x));
                        std::array<int,inverse_input_ints> a{};std::array<int,inverse_output_ints> b{};
                        unpack_input(x,a.data());
                        need(s.oracle(a.data(),b.data(),1,s.cpu)==0,"compact CPU inverse block");
                        auto y=pack_output(b.data(),x.size);std::memcpy(static_cast<unsigned char*>(dst.host)+i*sizeof(y),&y,sizeof(y));
                    }else need(s.oracle(static_cast<const int*>(src.host)+i*inverse_input_ints,
                                  static_cast<int*>(dst.host)+i*inverse_output_ints,1,s.cpu)==0,"actual CPU inverse block");
                }
                ++cpu_calls;return std::make_unique<Done>(op);
            }
            return std::make_unique<CudaCompletion>(op,[&,step]{
                busy=true;
                if(step.kind==StepKind::transfer){
                    need(step.device==3,"actual DMA route");
                    auto& src=live.at({step.version,step.from});auto& dst=live.at({step.version,step.to});
                    need(src.bytes==step.bytes&&dst.bytes==step.bytes,"actual DMA extent");
                    if((step.version==in||(upload_ref&&step.version==ref))&&step.from==1&&step.to==2){check(s.api.h2d(dst.device,src.host,step.bytes,s.stream),"H2D");up+=step.bytes;}
                    else if(step.version==out&&step.from==2&&step.to==1){check(s.api.d2h(dst.host,src.device,step.bytes,s.stream),"D2H");down+=step.bytes;}
                    else throw std::runtime_error("unexpected inverse transfer");
                    ++copies;
                }else{
                    if(s.projected&&step.implementation==7311){
                        need(launches==1,"projection predecessor");auto& a=live.at({in,2});auto& m=live.at({mid,2});auto& b=live.at({out,2});auto n=count;
                        check(s.api.memset(b.device,0,b.bytes,s.stream),"clear projection");void* args[]{&a.device,&m.device,&b.device,&n};
                        check(s.api.launch(s.projector,n,1,1,64,1,1,0,s.stream,args,nullptr),"inverse projection");++launches;
                    }else{
                    need(step.kind==StepKind::compute&&step.device==2&&step.implementation==s.gpu_impl()&&!launches,"actual inverse CUDA implementation");
                    auto& src=live.at({in,2});auto& dst=live.at({s.projected?mid:out,2});auto n=count;
                    check(s.api.memset(dst.device,0,dst.bytes,s.stream),"clear wire output");
                    void* args[]{&src.device,&dst.device,&n};
                    if(s.resident_ref){auto& rr=live.at({ref,2});void* resident_args[]{&src.device,&dst.device,&n,&rr.device};check(s.api.launch(s.kernel,n,1,1,64,1,1,0,s.stream,resident_args,nullptr),"resident inverse");}
                    else check(s.api.launch(s.kernel,n,1,1,64,1,1,0,s.stream,args,nullptr),"inverse_blocks");
                    ++launches;
                    if(fault){s.fault_launched=true;throw std::runtime_error("injected actual inverse launch");}
                    }
                }
                check(s.api.record(s.event,s.stream),"inverse event");
            },[this]{
                const int rc=s.api.query(s.event);if(rc==600)return false;check(rc,"inverse query");busy=false;return true;
            },[this]{s.poisoned=true;const bool ok=s.sync();busy=false;return ok;});
        }
        void retire(ReplicaKey k)override{
            auto& b=live.at(k);need(!busy,"retire active inverse backing");
            if(s.backing)s.backing->retire(slot(k),k.first);
            else{
                if(b.host){check(s.api.unpin(b.host),"unpin");b.host=nullptr;++s.counters.backing_frees;}
                if(b.device){check(s.api.free(b.device),"free");b.device=0;++s.counters.backing_frees;}
            }
            live.erase(k);++retired;
        }
        void finish()override{
            need(live.empty()&&!busy&&launches==(s.projected?2u:uint64_t(gpu_route))&&cpu_calls==uint64_t(!gpu_route)&&copies==(gpu_route?2u+unsigned(upload_ref):0u)&&commits==1&&retired==(s.resident_ref?5u+unsigned(upload_ref):s.projected?5u:gpu_route?4u:2u)&&(!s.backing||s.backing->idle()),"actual inverse terminal");stopped=true;
        }
        bool abort()noexcept override{
            if(stopped)return abort_ok;
            if(aborted)return abort_ok;
            aborted=true;s.poisoned=true;bool ok=s.sync();busy=false;
            if(ok&&!s.backing)for(auto& [k,b]:live){
                (void)k;
                if(b.device){ok=s.api.free(b.device)==0&&ok;b.device=0;}
                if(b.host){ok=s.api.unpin(b.host)==0&&ok;b.host=nullptr;}
            }
            // Context destruction invalidates device allocation; if prior
            // quiescence/cleanup failed, never certify safe abort.
            ok=s.close()&&ok;live.clear();stopped=true;abort_ok=ok;return ok;
        }
    };
    void execute(std::span<const int> input,std::span<int> output,unsigned n,bool fault,bool packed_result=false,std::span<const InverseRegion> regions={}){
        const size_t words=packed_result?inverse_packed_output_ints:inverse_output_ints;
        need(!packed_result||narrow(),"packed result route required");
        need(!closed&&!poisoned&&!active&&owner==std::this_thread::get_id()&&sched_getcpu()==cpu&&n&&n<=batch_limit&&input.size()==n*inverse_input_ints&&output.size()==n*words,"actual inverse batch scope");
        active=true;
        try{
            // Reject malformed mandatory wire before any device operation.
            for(unsigned i=0;i<n;++i){
                auto a=input.subspan(i*inverse_input_ints,inverse_input_ints);
                need((a[0]==16||a[0]==32||a[0]==64)&&a[1]==208&&a[2]==0,"actual inverse input header");
                const size_t size=a[0],tw=std::min<size_t>(size,32);
                for(size_t j=0;j<tw*tw;++j)need(a[3+j]>=-1023&&a[3+j]<=1023,"inverse input coefficient range");
                for(size_t j=0;j<size*size;++j)need(a[1027+j]>=0&&a[1027+j]<=255,"inverse input prediction range");
            }
            PackedInput packed;
            if(shared_input){
                const auto started=std::chrono::steady_clock::now();
                packed=resident_ref?pack_reference(input,n,regions):pack_shared(input,n);
                counters.pack_ns+=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-started).count();
            }
            const auto planning_started=std::chrono::steady_clock::now();
            const uint64_t scratch=counters.scratch_per_block*n;
            Credits gpu{};gpu[Resource::task_slots]=gpu[Resource::event_slots]=1;
            gpu[Resource::device_bytes]=gpu[Resource::scratch_bytes]=scratch;
            Credits cpu_credit{};cpu_credit[Resource::cpu_lanes]=cpu_credit[Resource::task_slots]=cpu_credit[Resource::event_slots]=1;
            Capability cap{7301,gpu_impl(),7301,2,DeviceKind::cuda,1,batch_limit,false,false,false,gpu};
            Capability cpu_cap{7301,cpu_impl(),7301,1,DeviceKind::cpu,1,batch_limit,false,false,false,cpu_credit};
            Capability commit{7302,7302,7302,1,DeviceKind::cpu,1,batch_limit,false,false,false,cpu_credit};
            VariantRequirements requirement{};requirement.minimum_cuda=ComputeCapability{7,0};requirement.needs_streams=requirement.needs_events=true;
            Credits project_credit{};project_credit[Resource::task_slots]=project_credit[Resource::event_slots]=1;
            Capability project{7311,7311,7311,2,DeviceKind::cuda,1,batch_limit,false,false,false,project_credit};
            Capability publish{7312,7312,7312,1,DeviceKind::cpu,1,batch_limit,false,false,false,cpu_credit};
            std::vector<RegisteredVariant> registry{{cap,requirement,ReaderProofMode::terminal},{cpu_cap,{},ReaderProofMode::terminal},{commit,{},ReaderProofMode::terminal}};
            if(projected)registry.push_back({project,requirement,ReaderProofMode::terminal});
            if(narrow())registry.push_back({publish,{},ReaderProofMode::terminal});
            CudaDescription cuda{};cuda.architecture=ComputeCapability{unsigned(major),unsigned(minor)};
            cuda.multiprocessors=unsigned(sms);cuda.warp_size=unsigned(warp);cuda.max_block_threads=unsigned(threads);cuda.streams=cuda.events=true;
            std::array<HardwareDevice,3> devices{{{1,1,DeviceKind::cpu,true,1,{}},{2,2,DeviceKind::cuda,true,1,cuda},{3,0,DeviceKind::dma,true,1,{}}}};
            std::array<HardwareStorage,2> storage{{{1,Location::pinned,pinned_cap,4},{2,Location::device,device_cap,4}}};
            std::array<HardwareLink,2> links{{{41,1,2,3,4,4},{42,2,1,3,4,4}}};
            HardwareProfileView hw{7301,host,profile,devices,storage,links};
            const Id batch=next++;
            DataVersion in{7301,1,batch},out{7301,2,batch};
            const uint64_t ib=shared_input?packed.bytes.size():n*(compact?sizeof(CompactInverseInput):inverse_input_ints*sizeof(int)),ob=n*(narrow()?sizeof(ProjectedInverseOutput):compact?sizeof(CompactInverseOutput):inverse_output_ints*sizeof(int)),mb=n*sizeof(CompactInverseOutput);
            DataVersion mid{7301,3,batch},ref{7301,4,batch};
            const bool upload_ref=resident_ref&&!reference_ready;
            std::vector<DeclaredVersion> versions{{in,ib,VersionOrigin::external,false,true},{out,ob,VersionOrigin::produced,false,true}};
            if(projected)versions.push_back({mid,mb,VersionOrigin::produced,false,true});
            if(resident_ref)versions.push_back({ref,reference.size(),VersionOrigin::external,false,true});
            std::vector<DataAccess> access{{in,0,ib,false},{out,0,ob,true}};
            if(resident_ref)access.push_back({ref,0,reference.size(),false});
            std::array<Capability,2> candidates{cap,cpu_cap};
            std::vector<TaskDeclaration> task{{{batch,cap.operation,1,batch,{},access,n},cap.equivalence,candidates}};
            std::array<DataAccess,3> project_access{{{in,0,ib,false},{mid,0,mb,false},{out,0,ob,true}}};
            std::array<DataAccess,1> publish_access{{{out,0,ob,false}}};
            if(narrow()){if(projected)access[1]={mid,0,mb,true};task.clear();task.push_back({{batch,cap.operation,0,0,{},access,n},cap.equivalence,{&cap,1}});if(projected)task.push_back({{batch+1,project.operation,0,0,{},project_access,n},project.equivalence,{&project,1}});task.push_back({{batch+2,publish.operation,0,0,{},publish_access,n},publish.equivalence,{&publish,1}});}
            auto graph=generate_semantic_graph({versions,task,{}});need(bool(graph.graph),"actual inverse semantic graph");
            std::vector<InitialReplica> replicas{{in,1}};
            if(resident_ref)replicas.push_back({ref,upload_ref?1u:2u});
            std::vector<RegisteredCommit> commits{{1,commit}};if(narrow())commits.clear();
            auto key=[&](Capability x){CostEvidenceKey k{};k.subject=CostSubject::compute;k.hardware=k.toolchain=k.driver=k.provider=7301;
                k.operation=x.operation;k.implementation=x.implementation;k.equivalence=x.equivalence;k.device=x.device;
                k.shape=k.layout=k.residency=k.pressure=k.protocol=7301;k.precision=32;k.work_units=n;k.batch=n;
                if(compact){k.layout=k.protocol=7306;k.provider=7306;}
                if(fused){k.layout=k.protocol=k.provider=gpu_impl();}
                if(packed_result)k.protocol=7315;
                if(persistent)k.residency=7307;
                k.workers=x.device==1?1:0;k.slots=x.device==2?1:0;k.link=k.bytes=0;return k;};
            auto gk=key(cap),cpu_k=key(cpu_cap),ck=key(commit),uk=gk,dk=gk;
            uk.subject=dk.subject=CostSubject::transfer;uk.device=dk.device=3;uk.link=41;dk.link=42;
            uk.bytes=ib;dk.bytes=ob;uk.work_units=dk.work_units=1;
            auto query=[&](CostEvidenceKey k,CostWindowKind kind){return CostQuery{k,profile.snapshot,7301,7301,kind};};
            std::vector<RouteCostQuery> qs{{batch,query(gk,CostWindowKind::route_service)},{batch,query(cpu_k,CostWindowKind::route_service)}};
            auto pk=key(project),hk=key(publish);if(narrow()){qs.resize(1);if(projected)qs.push_back({batch+1,query(pk,CostWindowKind::route_service)});qs.push_back({batch+2,query(hk,CostWindowKind::route_service)});}
            std::vector<CommitCostQuery> cs{{batch,query(ck,CostWindowKind::route_service)}};if(narrow())cs.clear();
            std::vector<TransferCostQuery> ts{{41,ib,query(uk,CostWindowKind::transfer_host)},{42,ob,query(dk,CostWindowKind::transfer_host)}};
            std::vector<ConservativeCost> prices{{gk,profile.snapshot,7301,CostWindowKind::route_service,100000000},
                {cpu_k,profile.snapshot,7305,CostWindowKind::route_service,100000000},
                {ck,profile.snapshot,7302,CostWindowKind::route_service,100000000},{uk,profile.snapshot,7303,CostWindowKind::transfer_host,100000000},
                {dk,profile.snapshot,7304,CostWindowKind::transfer_host,100000000}};
            if(upload_ref){auto rk=uk;rk.bytes=reference.size();ts.push_back({41,reference.size(),query(rk,CostWindowKind::transfer_host)});prices.push_back({rk,profile.snapshot,7313,CostWindowKind::transfer_host,100000000});}
            if(projected)prices.push_back({pk,profile.snapshot,7311,CostWindowKind::route_service,100000000});
            if(narrow())prices.push_back({hk,profile.snapshot,7312,CostWindowKind::route_service,100000000});
            OptimizationInput opt{};opt.variants=registry;opt.replicas=replicas;opt.queries=qs;opt.copies=ts;
            opt.commits=commits;opt.commit_queries=cs;opt.fallback=prices;opt.control_bytes=control;
            opt.limits.placement=placement==InversePlacement::gpu_first?PlacementPolicy::prefer_cuda:PlacementPolicy::prefer_cpu;
            auto result=optimize_frontier(*graph.graph,hw,opt);
            need(result.registered.selected==std::optional<Id>(0)&&result.registered.baseline.status==PhysicalStatus::valid&&
                result.edges.status==EdgeRewriteStatus::valid&&!result.select_edges&&result.edges.certificates.empty(),"actual inverse generated identity");
            auto& plan=result.registered.baseline;
            const auto chosen=std::find_if(plan.plan.steps.begin(),plan.plan.steps.end(),[](const auto& step){return step.kind==StepKind::compute;});
            need(chosen!=plan.plan.steps.end()&&(chosen->implementation==gpu_impl()||chosen->implementation==cpu_impl()),"selected actual inverse implementation");
            const bool gpu_route=chosen->implementation==gpu_impl();
            need(!fault||gpu_route,"fault requires actual GPU route");
            counters.planning_ns+=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-planning_started).count();
            Backend backend(*this,in,out,input,n,fault,gpu_route,packed.bytes,packed_result);
            auto stats=execute_generated_plan(plan,backend,true,DeviceDispatch::queues,false,DeviceExecution::epoch_barrier);
            need(stats.computes==(projected?3u:fused?2u:1u)&&stats.transfers==(gpu_route?2u+unsigned(upload_ref):0u)&&stats.commits==(narrow()?0u:1u)&&
                stats.proofs==(projected?5u:gpu_route?4u+unsigned(upload_ref):2u)&&stats.retired==(resident_ref?5u+unsigned(upload_ref):projected?5u:gpu_route?4u:2u)&&
                stats.terminal==Credits{}&&stats.h2d==(gpu_route?ib+(upload_ref?reference.size():0):0)&&stats.d2h==(gpu_route?ob:0),"actual inverse proof and DMA");
            // Structural validation is always required. The explicit paired
            // experiment skips only the redundant full CPU inverse, not
            // identity, arithmetic error, range or reconstruction checks.
            std::vector<int> expected(inverse_output_ints);
            for(unsigned i=0;i<n;++i){
                auto a=input.subspan(i*inverse_input_ints,inverse_input_ints);
                auto b=std::span<const int>(backend.staged).subspan(i*words,words);
                const size_t size=a[0],tw=std::min<size_t>(size,32);
                need(b[0]==a[2]&&b[1]>=0,"inverse status identity");
                if(b[1]){
                    int axis=(b[1]-1)/(64*4096),v=(b[1]-1)%(64*4096);
                    need(axis<2&&v/4096<int(size)&&v%4096>0&&(v%4096-1)/128>=2&&(v%4096-1)/128<=31,"inverse arithmetic failure identity");
                    ++counters.failed_wire;
                }else{
                    if(!narrow())for(size_t k=0;k<tw*tw;++k)need(b[2+k]>=-32768&&b[2+k]<=32767,"inverse dequant range");
                    if(!packed_result)for(size_t k=0;k<size*size;++k){
                        const int res=b[1026+k],rec=b[5122+k];
                        need(narrow()?(res==INT32_MIN&&rec>=0&&rec<=255):(res>=-16384&&res<=16383&&rec==std::clamp(a[1027+k]+res,0,255)),"inverse reconstruction consistency");
                    }
                }
                ++counters.structurally_checked;
                if(audit==InverseAudit::full){
                    const auto start=std::chrono::steady_clock::now();
                    std::fill(expected.begin(),expected.end(),0);
                    need(oracle(a.data(),expected.data(),1,cpu)==0&&b[0]==expected[0]&&b[1]==expected[1],"exact inverse status identity");
                    if(!b[1])need((narrow()||(std::equal(b.begin()+2,b.begin()+2+tw*tw,expected.begin()+2)&&
                        std::equal(b.begin()+1026,b.begin()+1026+size*size,expected.begin()+1026)))&&
                        (packed_result?std::equal(reinterpret_cast<const unsigned char*>(b.data()+2),reinterpret_cast<const unsigned char*>(b.data()+2)+size*size,expected.begin()+5122):std::equal(b.begin()+5122,b.begin()+5122+size*size,expected.begin()+5122)),"actual exact inverse wire values");
                    counters.oracle_ns+=std::chrono::duration_cast<std::chrono::nanoseconds>(std::chrono::steady_clock::now()-start).count();
                    ++counters.compared;
                }
            }
            std::copy(backend.staged.begin(),backend.staged.end(),output.begin());
            counters.host_result_bytes+=output.size_bytes();
            counters.host_result_peak_bytes=std::max<uint64_t>(counters.host_result_peak_bytes,output.size_bytes()+backend.staged.size()*sizeof(int));
            if(resident_ref){reference_ready=true;counters.reference_reads+=n;counters.reference_uploads+=unsigned(upload_ref);}
            counters.shared_prediction_hits+=packed.hits;counters.shared_prediction_bytes_saved+=packed.saved;counters.packed_input_bytes+=ib;
            ++counters.batches;counters.blocks+=n;counters.max_batch_blocks=std::max<uint64_t>(counters.max_batch_blocks,n);if(narrow()){++counters.resident_projections;++counters.host_publications;if(fused)++counters.fused_projections;}
            if(gpu_route){counters.gpu_launches+=backend.launches;counters.proofs+=stats.proofs;
                counters.transfers+=stats.transfers;counters.h2d+=stats.h2d;counters.d2h+=stats.d2h;counters.commits+=stats.commits;counters.retired+=stats.retired;
            }else{++counters.cpu_batches;counters.cpu_proofs+=stats.proofs;counters.cpu_commits+=stats.commits;counters.cpu_retired+=stats.retired;}
            counters.peak_device_bytes=std::max(counters.peak_device_bytes,stats.resident[Resource::device_bytes]+(gpu_route?scratch:0));
            counters.peak_pinned_bytes=std::max(counters.peak_pinned_bytes,stats.resident[Resource::pinned_bytes]);counters.wall_ns+=stats.wall_ns;
            backing_stats();active=false;
        }catch(...){active=false;poisoned=true;const bool ok=close();need(ok,"inverse cleanup not certified");if(fault)need(fault_launched,"fault before actual inverse launch");throw;}
    }
};
InversePhysicalSession::InversePhysicalSession(const char* c,const char* a,const HostSnapshot& h,const ResourceProfile& p,InverseAudit audit,InversePlacement placement,InverseWire wire,InverseBacking backing,unsigned max_blocks):impl_(std::make_unique<Impl>(c,a,h,p,audit,placement,wire,backing,max_blocks)){}
InversePhysicalSession::~InversePhysicalSession()=default;
void InversePhysicalSession::execute(std::span<const int> i,std::span<int> o,unsigned n,bool fault){impl_->execute(i,o,n,fault);}
void InversePhysicalSession::bind_reference(unsigned w,unsigned h,std::span<const CodecBinding> b){impl_->bind_reference(w,h,b);}
void InversePhysicalSession::execute_packed(std::span<const int> i,std::span<int> o,unsigned n,bool fault){impl_->execute(i,o,n,fault,true);}
void InversePhysicalSession::execute_regions(std::span<const int> i,std::span<int> o,unsigned n,std::span<const InverseRegion> r,bool fault){impl_->execute(i,o,n,fault,true,r);}
bool InversePhysicalSession::close()noexcept{return impl_->close();}
const InverseRouteStats& InversePhysicalSession::stats()const noexcept{return impl_->counters;}
bool InversePhysicalSession::failed()const noexcept{return impl_->poisoned;}
}
