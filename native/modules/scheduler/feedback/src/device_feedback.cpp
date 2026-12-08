#include "hetero/device_feedback.hpp"
#include <chrono>
#include <algorithm>
#include <charconv>
#include <cctype>
#include <sstream>
#include <set>
#include <stdexcept>
namespace hetero {
namespace {
using Clock=std::chrono::steady_clock;
uint64_t elapsed(Clock::time_point t){return std::chrono::duration_cast<std::chrono::nanoseconds>(Clock::now()-t).count();}
void need(bool ok,const char* msg){if(!ok)throw std::logic_error(msg);}
std::vector<uint64_t> topology(const PlanRequest& r){
    need(r.profile.snapshot&&r.profile.admitted.valid()&&r.devices.size()<=64&&r.storage.size()<=64&&r.links.size()<=128&&r.profile.cpu_ids.size()<=1024,"feedback profile bounds");
    const auto& p=r.profile;
    std::vector<uint64_t> a{p.snapshot,p.logical_cpus,p.physical_cores,p.avx2,p.avx512f,p.gpu_admitted,r.commit_device,p.cpu_ids.size()};
    for(int i:p.cpu_ids){need(i>=0,"CPU identity");a.push_back(uint64_t(i));}
    a.insert(a.end(),p.admitted.v.begin(),p.admitted.v.end());
    a.push_back(r.devices.size());
    for(auto d:r.devices)a.insert(a.end(),{d.id,uint64_t(d.kind),d.storage,d.lanes});
    a.push_back(r.storage.size());
    for(auto s:r.storage)a.insert(a.end(),{s.id,uint64_t(s.location),s.bytes});
    a.push_back(r.links.size());
    for(auto l:r.links)a.insert(a.end(),{l.from,l.to,l.engine,l.bytes_per_us,l.latency_ns,uint64_t(l.cost_kind)});
    a.insert(a.end(),{r.limits.tasks,r.limits.variants_per_task,r.limits.steps,r.limits.attempts,r.limits.descriptors,r.limits.epoch_tasks});
    return a;
}
std::vector<uint64_t> signature(const PlanTask& t,const Variant& v,const std::map<DataVersion,uint64_t>& sizes){
    const auto& c=v.capability;
    std::vector<uint64_t> a{t.equivalence,c.equivalence,uint64_t(c.kind),c.min_items,c.max_items,c.split,c.batch,c.fuse,t.semantic.accesses.size()};
    a.insert(a.end(),c.resources.v.begin(),c.resources.v.end());
    for(auto access:t.semantic.accesses)a.insert(a.end(),{access.offset,access.bytes,access.write,sizes.at(access.data)});
    return a;
}
}
DeviceFeedbackSession::DeviceFeedbackSession(Id scope,const PlanRequest& r,uint64_t control,DeviceExecution mode,bool serialized,bool live_replan):
    scope_(scope),control_(control),serialized_(serialized),live_replan_(live_replan),execution_(mode),topology_(topology(r)){
    if(live_replan_)topology_.push_back(1);
    need(scope&&control&&control<r.profile.admitted[Resource::host_bytes],"feedback session");
}
DeviceFeedbackResult DeviceFeedbackSession::execute(Id scope,Id window,PlanRequest r,DevicePlanBackend& backend){
    need(!busy_&&scope==scope_&&window>last_window_&&[&]{auto t=topology(r);if(live_replan_)t.push_back(1);return t==topology_;}(),"feedback scope/window/profile");
    need(!r.tasks.empty()&&r.tasks.size()<=128&&r.data.size()<=4096&&r.limits.steps<=1024,"feedback descriptor bounds");
    auto start=Clock::now();DeviceFeedbackResult result;result.window=window;result.cost_before=book_.version();
    auto next=book_;auto sigs=signatures_;
    std::map<Id,PlanDevice> devices;
    for(auto d:r.devices)need(d.lanes&&devices.emplace(d.id,d).second,"device identity");
    std::map<DataVersion,uint64_t> sizes;
    for(auto& d:r.data)need(d.sealed_ephemeral&&sizes.emplace(d.version,d.bytes).second,"sealed data identity");
    std::vector<PlanTask> tasks;std::vector<std::vector<Variant>> variants;
    tasks.reserve(r.tasks.size());variants.reserve(r.tasks.size());
    for(auto t:r.tasks){
        need(t.semantic.accesses.size()<=128&&t.variants.size()<=8,"feedback task bound");
        auto& vs=variants.emplace_back(t.variants.begin(),t.variants.end());
        for(auto& v:vs){
            auto& c=v.capability;auto d=devices.at(c.device);
            need(c.kind==d.kind&&c.operation==t.semantic.operation,"feedback capability identity");
            FeedbackKey key{c.operation,c.implementation,c.device,t.semantic.work_items,d.lanes};
            auto shape=signature(t,v,sizes);
            auto [it,inserted]=sigs.try_emplace(key,shape);
            need(inserted||it->second==shape,"cost key shape mismatch");
            next.seed(key,v.cost); // original conservative seeds only
            v.cost=next.estimate(key,v.cost);
            if(v.cost.kind==CostKind::measured)++result.measured_variants;
        }
        t.variants=vs;tasks.push_back(t);
    }
    r.tasks=tasks;
    result.observations.reserve(r.limits.steps);
    result.feedback_ns=elapsed(start);
    // Consume the window identity once execution begins. Failure does not
    // authorize replay or publish partial learned costs.
    last_window_=window;busy_=true;
    struct Guard{bool& busy;~Guard(){busy=false;}} guard{busy_};
    auto ingest=[&](const DeviceObservation& o){
        if(o.kind!=StepKind::compute)return;
        FeedbackKey key{o.operation,o.implementation,o.device,o.items,o.lanes};
        need(sigs.contains(key),"unknown actual route");
        if(next.observe(key,o.elapsed_ns))++result.updates;
    };
    const bool pre_resident=!r.limits.epoch_tasks&&r.links.empty()&&
        std::all_of(r.tasks.begin(),r.tasks.end(),[](const PlanTask& t){
            return !t.semantic.commit_domain&&std::none_of(t.semantic.accesses.begin(),t.semantic.accesses.end(),[](auto a){return a.write;});
        })&&std::all_of(r.data.begin(),r.data.end(),[](const PlanData& d){return !d.initial_locations.empty();});
    DeviceRouteSelector select;
    if(live_replan_)select=[&](const PlanStep& step,std::span<const Variant> vs)->std::optional<DeviceRouteChoice>{
        auto task=std::find_if(tasks.begin(),tasks.end(),[&](const PlanTask& t){return t.semantic.task==step.task;});
        need(task!=tasks.end(),"feedback task");
        const auto& d=devices.at(step.device);
        const Variant* current=nullptr;const Variant* best=nullptr;uint64_t best_ns=UINT64_MAX,current_ns=0;
        for(const auto& v:vs){
            const auto& c=v.capability;const auto& target=devices.at(c.device);
            if(c.equivalence!=task->equivalence||(!pre_resident&&(target.storage!=d.storage||target.kind!=d.kind||c.resources!=step.charge)))continue;
            auto cost=next.estimate({c.operation,c.implementation,c.device,task->semantic.work_items,target.lanes},v.cost);
            if(c.device==step.device&&c.implementation==step.implementation){current=&v;current_ns=cost.ns;}
            if(cost.ns<best_ns){best=&v;best_ns=cost.ns;}
        }
        if(!current||!best||best_ns*100>=current_ns*85)return {};
        return DeviceRouteChoice{best->capability.device,best->capability.implementation,next.version()};
    };
    result.execution=execute_device_plan(r,control_,backend,serialized_,DeviceDispatch::queues,false,execution_,[&](const DeviceObservation& o){
        need(result.observations.size()<r.limits.steps,"observation budget");
        result.observations.push_back(o);
        if(live_replan_){auto begin=Clock::now();ingest(o);result.feedback_ns+=elapsed(begin);}
    },std::move(select));
    result.feedback_ns+=result.execution.route_policy_ns;
    start=Clock::now();
    need(result.execution.terminal==Credits{}&&result.observations.size()==result.execution.completed_steps,"complete observation window");
    std::set<size_t> steps;
    for(auto o:result.observations){
        need(o.step<result.execution.completed_steps&&steps.insert(o.step).second&&o.elapsed_ns,"actual observation identity");
        if(!live_replan_)ingest(o);
    }
    result.cost_after=next.version();
    book_=std::move(next);signatures_=std::move(sigs);result.feedback_ns+=elapsed(start);
    return result;
}
namespace {
constexpr size_t catalog_bound=1024*1024;
bool digest(const std::string& a){
    if(a.size()!=64)return false;
    for(char c:a)if(!((c>='0'&&c<='9')||(c>='a'&&c<='f')))return false;
    return true;
}
class Tokens {
    std::istream& in;size_t bytes{};
public:
    explicit Tokens(std::istream& s):in(s){}
    std::string next(){
        std::string a;char c;
        while(in.get(c)){
            need(++bytes<=catalog_bound,"snapshot byte limit");
            if(std::isspace(static_cast<unsigned char>(c))){if(!a.empty())return a;continue;}
            need(a.size()<128&&static_cast<unsigned char>(c)>=33&&static_cast<unsigned char>(c)<=126,"snapshot token");
            a+=c;
        }
        need(in.eof()&&!in.bad(),"snapshot read");return a;
    }
    uint64_t number(){
        auto a=next();uint64_t v{};
        auto [p,e]=std::from_chars(a.data(),a.data()+a.size(),v);
        need(!a.empty()&&e==std::errc{}&&p==a.data()+a.size(),"snapshot number");return v;
    }
};
}
void DeviceFeedbackSession::write_snapshot(std::ostream& out,const std::string& evidence)const{
    need(!busy_&&last_window_&&digest(evidence),"snapshot state or evidence");
    std::ostringstream s;
    s<<"HETERO_DEVICE_COST_V1 "<<evidence<<' '<<scope_<<' '<<control_<<' '<<unsigned(execution_)<<' '<<serialized_
        <<' '<<last_window_<<' '<<book_.version_<<' '<<topology_.size()<<' '<<book_.rows_.size()<<'\n';
    for(auto x:topology_)s<<x<<' ';
    s<<'\n';
    for(auto& [k,r]:book_.rows_){
        auto& e=r.estimate;auto& shape=signatures_.at(k);
        s<<k.operation<<' '<<k.implementation<<' '<<k.device<<' '<<k.items<<' '<<k.lanes<<' '
            <<r.seed.ns<<' '<<unsigned(e.cost.kind)<<' '<<e.cost.ns<<' '<<e.samples<<' '<<e.p50_ns<<' '<<e.p90_ns<<' '<<e.version<<' '<<shape.size();
        for(auto x:shape)s<<' '<<x;
        s<<'\n';
    }
    auto bytes=s.str();need(bytes.size()<=catalog_bound,"snapshot byte limit");
    out<<bytes;need(bool(out),"snapshot write");
}
void DeviceFeedbackSession::restore_snapshot(std::istream& in,const std::string& expected){
    need(!busy_&&!last_window_&&book_.rows_.empty()&&digest(expected),"restore requires fresh exact session");
    Tokens t(in);
    need(t.next()=="HETERO_DEVICE_COST_V1"&&t.next()==expected,"snapshot schema/evidence");
    need(t.number()==scope_&&t.number()==control_&&t.number()==unsigned(execution_)&&t.number()==unsigned(serialized_),"snapshot scope");
    auto window=t.number(),version=t.number(),size=t.number(),rows=t.number();
    need(window&&version&&size==topology_.size()&&rows&&rows<=1024,"snapshot bounds");
    for(auto x:topology_)need(t.number()==x,"snapshot topology");
    FeedbackBook next;std::map<FeedbackKey,std::vector<uint64_t>> shapes;
    Id latest=1;
    for(uint64_t i=0;i<rows;++i){
        FeedbackKey k{t.number(),t.number(),t.number(),t.number(),0};
        auto lanes=t.number();need(lanes&&lanes<=UINT32_MAX,"snapshot lanes");k.lanes=unsigned(lanes);
        auto seed=t.number(),kind=t.number(),cost=t.number(),samples=t.number(),p50=t.number(),p90=t.number(),v=t.number(),n=t.number();
        need(v&&v<=version&&n>=16&&n<=528&&!shapes.contains(k),"snapshot row");
        next.seed(k,{seed,CostKind::conservative});
        need(cost>=1000&&cost<=1000000000,"snapshot cost");
        if(kind==unsigned(CostKind::conservative))need(cost==seed&&!samples&&!p50&&!p90,"snapshot seed");
        else need(kind==unsigned(CostKind::measured)&&samples==6&&v>1&&p50>=1000&&p90>=p50&&p90<=1000000000,"snapshot measured");
        auto& r=next.rows_.at(k);r.estimate={{cost,CostKind(kind)},samples,p50,p90,v};
        auto& shape=shapes[k];shape.reserve(n);for(uint64_t j=0;j<n;++j)shape.push_back(t.number());
        latest=std::max(latest,v);
    }
    need(t.next().empty()&&latest==version,"snapshot terminal version");
    // Pending windows are deliberately reset. Loaded measurements still
    // undergo exact seed and shape matching on the next request.
    next.version_=version;book_=std::move(next);signatures_=std::move(shapes);last_window_=window;
}

}
