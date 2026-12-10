#include "rate_control.h"
#include <algorithm>
#include <array>
#include <iostream>
#include <memory>
#include <random>
#include <stdexcept>
using Ptr=std::unique_ptr<gav1_r5_rate,decltype(&gav1_r5_rate_destroy)>;
unsigned checks=0;
void need(bool b,const char* msg){++checks;if(!b)throw std::runtime_error(msg);}
Ptr create(unsigned q=160,unsigned rate=300000,unsigned cap=600000,unsigned initial=280000){gav1_r5_rate_config cfg{sizeof(cfg),rate,cap,initial,q};gav1_r5_rate* raw=nullptr;need(gav1_r5_rate_create(&cfg,&raw)==GAV1_OK,"create");return Ptr(raw,gav1_r5_rate_destroy);}
gav1_r5_rate_state state(gav1_r5_rate* s){gav1_r5_rate_state v{};need(gav1_r5_rate_get(s,&v)==GAV1_OK,"state");return v;}
struct Outcome{gav1_status status;gav1_r5_decision d;gav1_r5_rate_feedback f;std::array<unsigned,3> q;};
Outcome picture(gav1_r5_rate* s,unsigned complexity,const std::array<unsigned,8>& bits){
    gav1_r5_plan p{},next{};gav1_r5_decision d{};gav1_r5_rate_feedback f{};std::array<unsigned,3> seen{};unsigned n=0;
    need(gav1_r5_rate_begin(s,complexity,&p)==GAV1_OK,"begin");need(gav1_r5_rate_get_feedback(s,&f)==GAV1_INVALID,"feedback premature");
    const auto token=p.token;unsigned budget=p.budget_bits,room=p.room_bits,lo=UINT32_MAX,hi=0,best=UINT32_MAX,bq=0,bb=0;gav1_status rc;
    do{need(n<3&&p.trial==n+1&&p.token==token&&p.budget_bits==budget&&p.room_bits==room,"bounded immutable plan");need(p.qindex>=128&&p.qindex<=240&&(p.qindex-128)%16==0,"q legal");need(std::find(seen.begin(),seen.begin()+n,p.qindex)==seen.begin()+n,"distinct Q");seen[n++]=p.qindex;unsigned b=bits[(p.qindex-128)/16];lo=std::min(lo,b);hi=std::max(hi,b);unsigned e=b>budget?b-budget:budget-b;if(b<=room&&(e<best||(e==best&&p.qindex<bq))){best=e;bq=p.qindex;bb=b;}rc=gav1_r5_rate_observe(s,token,p.qindex,b,&next,&d);if(rc==GAV1_AGAIN)p=next;}while(rc==GAV1_AGAIN);
    need(gav1_r5_rate_get_feedback(s,&f)==GAV1_OK&&f.budget_bits==budget&&f.room_bits==room&&f.observed_min_bits==lo&&f.observed_max_bits==hi&&f.trial_count==n,"observed diagnostics");
    if(bq){need(rc==GAV1_OK&&d.qindex==bq&&d.bits==bb&&d.trial_count==n,"best observed feasible");need(bool(f.flags&GAV1_R5_RATE_WITHIN_TOLERANCE)==(uint64_t(best)*20<=budget),"tolerance truth");}
    else need(rc==GAV1_EXECUTION_FAILED&&(f.flags&GAV1_R5_RATE_NO_FEASIBLE),"explicit hold");
    need(bool(f.flags&GAV1_R5_RATE_TRIAL_LIMIT)==(n==3),"trial limit truth");
    return {rc,d,f,seen};
}
int main(){try{
    // Drain 10k, initial fullness 280k, corrected budget 12500. 160 -> 208 straddles; 192 is closer
    // by interpolation than the legacy directional probe at 176.
    auto s=create();auto z=picture(s.get(),128,{30000,27000,24000,18000,12600,7000,5000,4000});
    need(z.q==std::array<unsigned,3>{160,208,192}&&z.d.qindex==192&&z.d.bits==12600,"bracket witness");need(gav1_r5_rate_commit(s.get(),&z.d)==GAV1_OK,"commit bracket");
    s=create(128);z=picture(s.get(),128,{4000,3500,3000,2800,2000,1800,1500,1000});need((z.f.flags&GAV1_R5_RATE_Q_FLOOR_LOW)&&!(z.f.flags&GAV1_R5_RATE_WITHIN_TOLERANCE),"floor flag");need(gav1_r5_rate_commit(s.get(),&z.d)==GAV1_OK,"commit floor");
    s=create(240,30,10,10);z=picture(s.get(),128,{100,100,100,100,100,100,100,100});need((z.f.flags&GAV1_R5_RATE_NO_FEASIBLE)&&(z.f.flags&GAV1_R5_RATE_Q_CEILING_HIGH),"ceiling hold");need(gav1_r5_rate_abort(s.get(),1)==GAV1_OK&&!state(s.get()).frames,"abort unchanged");
    // Exact steady state: no systematic extra budget at half-full.
    s=create(160,300000,600000,300000);
    for(unsigned i=0;i<120;++i){
        auto before=state(s.get());gav1_r5_plan p{},next{};gav1_r5_decision d{};
        need(gav1_r5_rate_begin(s.get(),128,&p)==GAV1_OK&&p.budget_bits==10000,"unbiased nominal budget");
        need(gav1_r5_rate_observe(s.get(),p.token,p.qindex,10000,&next,&d)==GAV1_OK,"exact packet");
        need(gav1_r5_rate_commit(s.get(),&d)==GAV1_OK,"steady commit");
        auto after=state(s.get());need(after.fullness==before.fullness&&after.bits==before.bits+10000,"steady queue");
    }
    std::mt19937 rng(613);unsigned commits=0,holds=0,limits=0,floors=0,ceilings=0;
    // Deliberately nonmonotone synthetic observed sizes, not video or entropy.
    for(unsigned rate:{300001u,600007u,1200011u}){
        s=create(160,rate,rate*2,rate);uint64_t actual=0;
        for(unsigned i=0;i<600;++i){std::array<unsigned,8> b{};for(auto& x:b)x=8*(1+rng()%(rate/90));auto prior=state(s.get());z=picture(s.get(),1+rng()%1024,b);limits+=bool(z.f.flags&GAV1_R5_RATE_TRIAL_LIMIT);floors+=bool(z.f.flags&GAV1_R5_RATE_Q_FLOOR_LOW);ceilings+=bool(z.f.flags&GAV1_R5_RATE_Q_CEILING_HIGH);
            if(z.status==GAV1_OK){need(gav1_r5_rate_commit(s.get(),&z.d)==GAV1_OK,"commit");actual+=z.d.bits;++commits;}
            else{need(gav1_r5_rate_abort(s.get(),i+1)==GAV1_OK,"abort");++holds;}
            auto v=state(s.get());need(v.bits==actual&&v.fullness<=rate*2&&v.fullness+v.drained_bits==rate+actual,"queue conservation");need(v.drained_bits+v.underflow_bits==v.frames*rate/30,"fractional drain exact");need(v.frames==prior.frames+(z.status==GAV1_OK)&&!v.pending,"ordered commit");need(gav1_r5_rate_get_feedback(s.get(),&z.f)==GAV1_INVALID,"no stale feedback");
        }
    }
    std::cout<<"C01_BRACKET checks="<<checks<<" commits="<<commits<<" holds="<<holds<<" trial_limits="<<limits<<" floor="<<floors<<" ceiling="<<ceilings<<" PASS\n";
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
