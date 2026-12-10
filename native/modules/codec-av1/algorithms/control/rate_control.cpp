#include "rate_control.h"
#include <algorithm>
#include <array>
#include <cstdint>
#include <limits>
#include <new>
namespace {
bool legal(unsigned q){return q>=128&&q<=240&&(q-128)%16==0;}
unsigned qstep(unsigned q,int n){return unsigned(std::clamp(int(q)+16*n,128,240));}
unsigned distance(unsigned a,unsigned b){return a>b?a-b:b-a;}
struct Trial {unsigned q{},bits{};};
}
struct gav1_r5_rate {
    gav1_r5_rate_config cfg{};gav1_r5_rate_state state{};
    uint64_t sequence{};uint32_t pending_complexity{},drain{},after_drain{},room{},budget{},q{},count{};
    std::array<Trial,3> observed{};gav1_r5_decision selected{};bool decided{},failed{};
};
extern "C" gav1_status gav1_r5_rate_create(const gav1_r5_rate_config* c,gav1_r5_rate** out){
    if(!c||!out||*out||c->struct_size!=sizeof(*c)||c->target_bps<30||c->target_bps>100000000||!c->buffer_bits||c->buffer_bits>200000000||c->initial_fullness>c->buffer_bits||!legal(c->initial_qindex))return GAV1_INVALID;
    auto* s=new(std::nothrow) gav1_r5_rate;
    if(!s)return GAV1_NO_MEMORY;
    s->cfg=*c;s->state.fullness=c->initial_fullness;s->state.qindex=c->initial_qindex;s->state.complexity=128;*out=s;return GAV1_OK;
}
extern "C" void gav1_r5_rate_destroy(gav1_r5_rate* s){delete s;}
extern "C" gav1_status gav1_r5_rate_get(const gav1_r5_rate* s,gav1_r5_rate_state* out){if(!s||!out)return GAV1_INVALID;*out=s->state;return GAV1_OK;}
extern "C" gav1_status gav1_r5_rate_begin(gav1_r5_rate* s,uint32_t complexity,gav1_r5_plan* out){
    if(!s||!out||s->state.pending||!complexity||complexity>1024||s->sequence==UINT64_MAX||s->state.frames>=UINT64_MAX/100000000-1)return GAV1_INVALID;
    const auto target=s->cfg.target_bps;
    unsigned drain=unsigned((s->state.frames+1)*target/30-s->state.frames*target/30);
    unsigned after=s->state.fullness>drain?s->state.fullness-drain:0,room=s->cfg.buffer_bits-after;
    // Feedback is measured at the committed picture boundary, before drain.
    // At half-full steady state the nominal budget is exactly the drain.
    int64_t correction=(int64_t(s->cfg.buffer_bits/2)-s->state.fullness)/8;
    int64_t budget=std::clamp(int64_t(drain)+correction,int64_t(std::max(1u,drain/2)),int64_t(drain)*2);
    unsigned q=s->state.qindex;
    if(s->state.frames){
        int step=0;if(s->state.fullness>s->cfg.buffer_bits*3/4)++step;else if(s->state.fullness<s->cfg.buffer_bits/4)--step;
        if(complexity>2*s->state.complexity)++step;else if(2*complexity<s->state.complexity)--step;
        q=qstep(q,std::clamp(step,-1,1));
    }
    s->pending_complexity=complexity;s->drain=drain;s->after_drain=after;s->room=room;s->budget=std::min<unsigned>(budget,room);s->q=q;s->count=0;s->decided=s->failed=false;s->state.pending=1;
    *out={++s->sequence,q,s->budget,room,1};return GAV1_OK;
}
extern "C" gav1_status gav1_r5_rate_observe(gav1_r5_rate* s,uint64_t token,uint32_t q,uint32_t bits,gav1_r5_plan* next,gav1_r5_decision* out){
    if(!s||!next||!out||!s->state.pending||s->decided||s->failed||token!=s->sequence||q!=s->q||!bits||s->count>=3)return GAV1_INVALID;
    s->observed[s->count++]={q,bits};
    const Trial* best=nullptr;
    for(unsigned i=0;i<s->count;++i){auto& t=s->observed[i];if(t.bits<=s->room&&(!best||distance(t.bits,s->budget)<distance(best->bits,s->budget)||(distance(t.bits,s->budget)==distance(best->bits,s->budget)&&t.q<best->q)))best=&t;}
    bool close=best&&uint64_t(distance(best->bits,s->budget))*20<=s->budget;
    int direction=bits>s->budget?1:-1;
    // If no feasible candidate, only probe higher Q. Selection itself uses
    // observed bytes and never assumes monotone rate.
    if(!best)direction=1;
    unsigned desired=qstep(q,direction*(uint64_t(bits)*5>uint64_t(s->budget)*7||uint64_t(bits)*5<uint64_t(s->budget)*3?3:1));
    unsigned candidate=0;
    if(!close&&s->count<3){
        // Bracket interpolation is a proposal only. The selected result always
        // uses observed feasible bits, including nonmonotone responses.
        uint64_t best_error=UINT64_MAX;
        for(unsigned i=0;i<s->count;++i)for(unsigned j=i+1;j<s->count;++j){
            auto a=s->observed[i],b=s->observed[j];if(a.q>b.q)std::swap(a,b);
            if(!((a.bits<s->budget&&b.bits>s->budget)||(a.bits>s->budget&&b.bits<s->budget)))continue;
            auto span=b.q-a.q;
            for(unsigned c=a.q+16;c<b.q;c+=16){
                bool used=false;for(unsigned k=0;k<s->count;++k)used|=s->observed[k].q==c;
                if(used)continue;
                uint64_t estimate=uint64_t(a.bits)*(b.q-c)+uint64_t(b.bits)*(c-a.q),goal=uint64_t(s->budget)*span;
                uint64_t error=estimate>goal?estimate-goal:goal-estimate;
                if(!candidate||error<best_error||(error==best_error&&c<candidate)){candidate=c;best_error=error;}
            }
        }
        if(!candidate)for(unsigned c=128;c<=240;c+=16){
            if((direction>0&&c<=q)||(direction<0&&c>=q))continue;
            bool used=false;for(unsigned i=0;i<s->count;++i)used|=s->observed[i].q==c;
            if(!used&&(!candidate||distance(c,desired)<distance(candidate,desired)||(distance(c,desired)==distance(candidate,desired)&&distance(c,q)<distance(candidate,q))))candidate=c;
        }
    }
    if(candidate){s->q=candidate;*next={token,candidate,s->budget,s->room,s->count+1};return GAV1_AGAIN;}
    if(!best){s->failed=true;return GAV1_EXECUTION_FAILED;}
    s->selected={token,best->q,best->bits,s->count};s->decided=true;*out=s->selected;return GAV1_OK;
}
extern "C" gav1_status gav1_r5_rate_commit(gav1_r5_rate* s,const gav1_r5_decision* d){
    if(!s||!d||!s->state.pending||!s->decided||s->failed||d->token!=s->selected.token||d->qindex!=s->selected.qindex||d->bits!=s->selected.bits||d->trial_count!=s->selected.trial_count)return GAV1_INVALID;
    auto& v=s->state;unsigned actual_drain=std::min(v.fullness,s->drain),missing=s->drain-actual_drain;
    if(v.bits>UINT64_MAX-d->bits||v.drained_bits>UINT64_MAX-actual_drain||v.underflow_bits>UINT64_MAX-missing)return GAV1_INVALID;
    v.fullness=s->after_drain+d->bits;v.bits+=d->bits;v.drained_bits+=actual_drain;v.underflow_bits+=missing;++v.frames;v.qindex=d->qindex;v.complexity=s->pending_complexity;v.pending=0;s->decided=false;return GAV1_OK;
}
extern "C" gav1_status gav1_r5_rate_abort(gav1_r5_rate* s,uint64_t token){
    if(!s||!s->state.pending||token!=s->sequence)return GAV1_INVALID;
    s->state.pending=0;s->decided=s->failed=false;return GAV1_OK;
}
extern "C" gav1_status gav1_r5_rate_get_feedback(const gav1_r5_rate* s,gav1_r5_rate_feedback* out){
    if(!s||!out||!s->state.pending||(!s->decided&&!s->failed)||!s->count)return GAV1_INVALID;
    gav1_r5_rate_feedback f{s->budget,s->room,UINT32_MAX,0,0,s->count};
    for(unsigned i=0;i<s->count;++i){auto t=s->observed[i];
        f.observed_min_bits=std::min(f.observed_min_bits,t.bits);f.observed_max_bits=std::max(f.observed_max_bits,t.bits);
        if(t.q==128&&t.bits<s->budget&&uint64_t(distance(t.bits,s->budget))*20>s->budget)f.flags|=GAV1_R5_RATE_Q_FLOOR_LOW;
        if(t.q==240&&t.bits>s->budget&&uint64_t(distance(t.bits,s->budget))*20>s->budget)f.flags|=GAV1_R5_RATE_Q_CEILING_HIGH;
    }
    if(s->count==3)f.flags|=GAV1_R5_RATE_TRIAL_LIMIT;
    if(s->failed)f.flags|=GAV1_R5_RATE_NO_FEASIBLE;
    else if(uint64_t(distance(s->selected.bits,s->budget))*20<=s->budget)f.flags|=GAV1_R5_RATE_WITHIN_TOLERANCE;
    *out=f;return GAV1_OK;
}
