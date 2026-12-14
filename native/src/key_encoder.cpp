#include "gav1/key_encoder.hpp"
#include "gav1/native_quantizer.hpp"
#include "gav1/key_profile.h"
#include "gav1/entropy.h"
#include "gav1/core.hpp"
#include "gav1/continuous.hpp"
#include "gav1/residency.hpp"
#include <numeric>
#include <memory>
#include <algorithm>
#include <array>
#include <cmath>
#include <cstring>
#include <dlfcn.h>
#include <map>
#include <set>
#include <sched.h>
#include <stdexcept>
#include <tuple>
#include <limits>
#include <thread>
#include <atomic>
namespace gav1 {
namespace {
void need(bool b,const char* m){if(!b)throw std::runtime_error(m);}
#include "key_assets.inc"
constexpr int scan32[16]={0,1,32,64,33,2,3,34,65,96,128,97,66,35,4,5};
using Bytes=std::vector<uint8_t>;
using Cdf=std::vector<uint16_t>;
using Ctx=gav1_coeff_context;
struct Row {int field,x,y,p,ctx,s,ordinal=-1,pos=-1,level=-1;Cdf cdf;};
using Rows=std::vector<Row>;
void append(Rows& a,const Rows& b){a.insert(a.end(),b.begin(),b.end());}
void put(Bytes& b,uint64_t v,unsigned n){for(unsigned i=0;i<n;i++)b.push_back((v>>(8*i))&255);}
void f64(Bytes& b,double d){uint64_t x;std::memcpy(&x,&d,8);put(b,x,8);}
struct Sum {double hi{},lo{};void add(double x){double t=hi+x;if(std::abs(hi)>=std::abs(x))lo+=(hi-t)+x;else lo+=(x-t)+hi;hi=t;}double value()const{return lo!=0&&std::isfinite(lo)?hi+lo:hi;}};
double rate(const Rows& r){std::vector<uint16_t>w;w.reserve(r.size());for(auto& x:r)w.push_back(x.cdf[x.s]-(x.s?x.cdf[x.s-1]:0));double v=0;need(gav1_rate_sum(w.data(),w.size(),&v)==GAV1_OK,"rate");return v;}
template<size_t N>void sym(Rows& r,int f,int x,int y,int c,int v,const uint16_t(&cdf)[N]){need(v>=0&&size_t(v)<N,"symbol");r.push_back({f,x,y,-1,c,v,-1,-1,-1,Cdf(cdf,cdf+N)});}
void partition(Rows& r,int x,int y,int n,int c,int v){
#define P(N,C) if(n==N&&c==C){sym(r,12,x,y,c,v,partition##N##_##C);return;}
P(64,0)P(64,1)P(64,2)P(64,3)P(32,0)P(32,1)P(32,2)P(32,3)
#undef P
throw std::logic_error("partition context");
}
void depth(Rows&r,int x,int y,int n,int c,int v){
#define D(N,C) if(n==N&&c==C){sym(r,16,x,y,c,v,depth##N##_##C);return;}
D(64,0)D(64,1)D(64,2)D(32,0)D(32,1)D(32,2)
#undef D
throw std::logic_error("depth context");
}
struct SmallCell {int n{64};Ctx c{};};
struct Cell {int size{},skip{},tx{};std::array<Ctx,3> c{};std::array<SmallCell,4> grid{};};
struct Candidate {Bytes recon;Rows rows;std::vector<int> key;Ctx ctx{};std::array<Ctx,4> sub{};std::map<std::pair<int,int>,SmallCell> tree_grid;Rows tree_rows;bool split{},nonzero{};uint64_t sse{},sse_dc{};double bits{};int dc{};};
static double selected_lambda(int q);
thread_local double local_rd_lambda=0;
double active_lambda(){return local_rd_lambda>0?local_rd_lambda:selected_lambda(native_qindex());}
struct RdScope {
 double prior;
 explicit RdScope(double value):prior(local_rd_lambda){local_rd_lambda=value;}
 ~RdScope(){local_rd_lambda=prior;}
 RdScope(const RdScope&)=delete;
};
auto score(const Candidate& c){return std::tuple(c.sse+active_lambda()*c.bits,c.bits,c.sse,c.key);}
using Anchor=int(*)(int,const unsigned char*,int,const int*,const int*,const int64_t*,int*,int64_t*,unsigned char*,int*);
using Inverse=int(*)(const int*,int*,unsigned,int);
using InterAnchor=int(*)(int,const unsigned char*,const unsigned char*,const int*,int,const int*,const int64_t*,int*,int64_t*,unsigned char*,int*);
struct Alg {
    void* lib{};Anchor anchor{};Inverse inverse{};InterAnchor inter_anchor{};int cpu{};
    explicit Alg(const char* path){
        lib=dlopen(path,RTLD_NOW|RTLD_LOCAL);need(lib,"algorithm library");
        try{anchor=reinterpret_cast<Anchor>(dlsym(lib,"intra_anchor"));inverse=reinterpret_cast<Inverse>(dlsym(lib,"inverse_native_on_cpu"));inter_anchor=reinterpret_cast<InterAnchor>(dlsym(lib,"inter_anchor"));need(anchor&&inverse&&inter_anchor,"algorithm exports");
            cpu_set_t a;CPU_ZERO(&a);need(sched_getaffinity(0,sizeof a,&a)==0&&CPU_COUNT(&a)==1,"single admitted CPU affinity");cpu=sched_getcpu();need(cpu>=0&&CPU_ISSET(cpu,&a),"CPU");
        }catch(...){dlclose(lib);throw;}
    }
    ~Alg(){dlclose(lib);}
    Alg(const Alg&)=delete;
};
struct Tables {const int* levels;const int* basis;const int64_t* norm;};
#include "r8_qgrid_assets.inc"
Tables tables(int n){return selected_tables(native_qindex(),n);}
uint64_t error(const Bytes& a,const Bytes& b){need(a.size()==b.size(),"SSE shape");uint64_t v=0;for(size_t i=0;i<a.size();i++){int d=int(a[i])-b[i];v+=d*d;}return v;}
void coeff_rows(Candidate& c,const std::array<int,16>& q,int n,int p,int x,int y,const gav1_rate_profile* profile){
    gav1_sparse_coeff v{};v.tx_size=n;
    for(int i=0;i<16;i++){v.scan[i]=q[i];if(q[i])v.eob=i+1;}
    c.nonzero=v.eob!=0;
    std::array<gav1_coeff_row,GAV1_COEFF_ROWS_MAX> plan{};size_t count=0;
    need(gav1_coeff_plan(&v,profile->skip,profile->sign,profile->inter,plan.data(),plan.size(),&count,&c.ctx.cul_level,&c.ctx.dc_category)==GAV1_OK,"coeff plan");
    for(size_t i=0;i<count;i++){
        auto a=plan[i];auto e=profile->entry[a.field][a.context];need(e.count>=2&&a.symbol>=0&&a.symbol<e.count,"CDF entry");
        Cdf cdf;uint32_t sum=0;for(unsigned j=0;j<e.count;j++){sum+=profile->widths[e.offset+j];cdf.push_back(sum);}need(sum==32768,"CDF total");
        c.rows.push_back({a.field,x,y,p,a.context,a.symbol,a.ordinal,a.position,a.level,std::move(cdf)});
    }
    gav1_coeff_cost_result cost{};need(gav1_coeff_cost(&v,profile,&cost)==GAV1_OK&&cost.symbols==count&&cost.cul==c.ctx.cul_level&&cost.dc==c.ctx.dc_category,"coeff cost");
    c.bits=cost.bits;
    std::array<int,16> order{};for(int i=0;i<16;i++)order[i]=i;
    std::sort(order.begin(),order.end(),[](int a,int b){return scan32[a]<scan32[b];});
    for(int i:order)c.key.push_back(q[i]);
}
// Numerics carry no entropy context. Immutable candidates may be
// prepared before the corresponding causal consumer becomes ready.
using NumericChoice=NativeNumericChoice;
using Numeric=NativeNumeric;
const std::vector<std::pair<int,int>>& inter_levels(int n){
    static const auto all=[]{
        std::array<std::vector<std::pair<int,int>>,3> r;
        for(int i=0;i<3;i++){int n=16<<i;auto t=tables(n);std::map<int,int> best;
            for(int q=-1023;q<=1023;q++){int v=t.levels[q+1023];auto j=best.find(v);if(j==best.end()||std::pair(std::abs(q),q)<std::pair(std::abs(j->second),j->second))best[v]=q;}
            r[i].assign(best.begin(),best.end());
        }return r;
    }();need(n==16||n==32||n==64,"inter levels");return all[n==16?0:n==32?1:2];
}
struct NumericDraft {
    Numeric value;
    Bytes source,prediction;
    int n{};
    size_t first{};
    std::vector<std::array<int,16>> pending;
};
NumericDraft prepare_numeric(const Alg& alg,Bytes s,Bytes prediction,int n,int intra,std::vector<int>& input,const IntraAnchorAnalysis* analysis=nullptr,bool dense=true){
    auto t=tables(n);NumericDraft d;auto& z=d.value;NumericChoice base;base.recon.resize(n*n);int q=0;int64_t err=0;
    std::array<int,16> full{},anchor{},shortq{};
    need(s.size()==size_t(n*n)&&prediction.size()==s.size(),"numeric shape");
    if(intra>=0&&analysis){
        const auto& a=*analysis;int sum=0,ss=0;for(int v:s){sum+=v;ss+=v*v;}
        need(sum==a.sum&&ss==a.sum_squares&&a.count>0&&a.count<=5,"intra source analysis");
        std::tuple<int64_t,int,int> best{INT64_MAX,0,0};int pixel=0;
        for(auto [r,v]:inter_levels(n)){
            const int p=std::clamp(intra+r,0,255);
            const auto candidate=std::tuple<int64_t,int,int>{int64_t(ss)-2LL*p*sum+int64_t(n*n)*p*p,std::abs(v),v};
            if(candidate<best){best=candidate;pixel=p;}
        }
        err=std::get<0>(best);q=std::get<2>(best);
        need(pixel>=a.first&&pixel-a.first<a.count,"intra anchor coverage");
        std::copy(a.ac[pixel-a.first].begin(),a.ac[pixel-a.first].end(),full.begin()+1);
        std::fill(base.recon.begin(),base.recon.end(),pixel);
    }else if(intra>=0)need(alg.anchor(n,s.data(),intra,t.levels,t.basis,t.norm,&q,&err,base.recon.data(),full.data()+1)==0,"intra anchor");
    else{
        auto& levels=inter_levels(n);
        int diff=std::accumulate(s.begin(),s.end(),0)-std::accumulate(prediction.begin(),prediction.end(),0);
        double mean=double(diff)/s.size();auto j=std::lower_bound(levels.begin(),levels.end(),mean,[](auto a,double b){return a.first<b;})-levels.begin();
        std::vector<std::pair<int,int>> pairs{levels.begin()+std::max<ptrdiff_t>(0,j-2),levels.begin()+std::min<ptrdiff_t>(levels.size(),j+3)};pairs.push_back({0,0});
        std::sort(pairs.begin(),pairs.end());pairs.erase(std::unique(pairs.begin(),pairs.end()),pairs.end());
        std::array<int,12> flat{};need(pairs.size()<=6,"inter anchor pairs");
        for(size_t i=0;i<pairs.size();i++){flat[2*i]=pairs[i].first;flat[2*i+1]=pairs[i].second;}
        int selected=-1;need(alg.inter_anchor(n,s.data(),prediction.data(),flat.data(),pairs.size(),t.basis,t.norm,&selected,&err,base.recon.data(),full.data()+1)==0&&selected>=0&&size_t(selected)<pairs.size(),"inter anchor");q=pairs[selected].second;
    }
    need(q>=-1023&&q<=1023&&err>=0&&err<=n*n*65025&&error(s,base.recon)==uint64_t(err),"anchor identity");
    full[0]=anchor[0]=q;std::copy_n(full.begin(),5,shortq.begin());z.dc=q;z.anchor_sse=err;base.q=anchor;base.sse=err;
    z.proposals.push_back({0,anchor});z.choices.push_back(std::move(base));
    d.n=n;d.first=input.size()/inverse_input_ints;
    auto previous=anchor;
    for(auto& v:{shortq,full}){
        if(v==anchor||v==previous)continue;
        previous=v;z.proposals.push_back({1,v});
        need(std::all_of(v.begin()+1,v.end(),[](int a){return a>=-63&&a<=63;}),"AC proposal domain");
        ++z.ac;d.pending.push_back(v);
        if(!dense)continue;
        const size_t offset=input.size();input.resize(offset+inverse_input_ints);
        int* in=input.data()+offset;in[0]=n;in[1]=native_qindex();
        int stride=std::min(n,32);for(int i=0;i<16;i++)in[3+scan32[i]/32*stride+scan32[i]%32]=v[i];
        std::copy(prediction.begin(),prediction.end(),in+1027);
    }
    d.source=std::move(s);d.prediction=std::move(prediction);
    return d;
}
Numeric finish_numeric(NumericDraft d,std::span<const int> outputs,InverseResultMode mode=InverseResultMode::full){
    auto& z=d.value;const auto& s=d.source;const auto& prediction=d.prediction;
    const int n=d.n,stride=std::min(n,32);
    const auto err=z.anchor_sse;
    for(size_t i=0;i<d.pending.size();++i){
        const auto words=inverse_result_ints(mode);
        const size_t offset=(d.first+i)*words;
        need(offset<=outputs.size()&&outputs.size()-offset>=words,"inverse result extent");
        auto o=outputs.subspan(offset,words);
        need(o[0]==0&&o[1]>=0,"inverse ABI");
        if(o[1]){int axis=(o[1]-1)/(64*4096),a=(o[1]-1)%(64*4096),vec=a/4096,stage=(a%4096-1)/128;need(a%4096>0&&axis<2&&vec<n&&stage>=2&&stage<=31,"inverse arithmetic failure identity");continue;}
        NumericChoice choice;choice.q=d.pending[i];choice.recon.resize(n*n);
        if(mode==InverseResultMode::full)for(int k=0;k<stride*stride;k++)need(o[2+k]>=-32768&&o[2+k]<=32767,"dequant range");
        if(mode==InverseResultMode::packed_reconstruction){
            const auto* pixels=reinterpret_cast<const unsigned char*>(o.data()+2);
            std::copy_n(pixels,n*n,choice.recon.begin());
        }else for(int k=0;k<n*n;k++){int a=o[5122+k];need(a>=0&&a<=255&&(mode==InverseResultMode::reconstruction_only||(o[1026+k]>=-16384&&o[1026+k]<=16383)),"inverse range");choice.recon[k]=a;}
        choice.sse=error(s,choice.recon);if(choice.sse<=err)z.choices.push_back(std::move(choice));
    }
    std::array<int,16> zero{};
    if(std::none_of(z.choices.begin(),z.choices.end(),[](auto& c){return c.q==std::array<int,16>{};})){
        z.proposals.push_back({2,zero});z.choices.push_back({zero,prediction,error(s,prediction)});
    }
    return std::move(z);
}
Numeric numeric(const Alg& alg,const Bytes& s,const Bytes& prediction,int n,int intra,const IntraAnchorAnalysis* analysis=nullptr,const IntraSparseExecutor* sparse=nullptr){
    std::vector<int> input;
    auto draft=prepare_numeric(alg,s,prediction,n,intra,input,analysis,!sparse);
    if(sparse){
        need(intra>=0&&intra<=255&&std::all_of(prediction.begin(),prediction.end(),[&](auto p){return p==intra;}),"sparse constant prediction");
        need(draft.pending.size()<=2&&input.empty(),"ready-only sparse scope");
        std::vector<IntraSparseCandidate> req;
        for(auto q:draft.pending)req.push_back({n,int(native_qindex()),0,intra,q});
        std::vector<IntraSparseResult> res(req.size());
        for(auto& r:res){r.identity=-1;r.status=-1;}
        if(!req.empty())(*sparse)(req,res);
        std::vector<int> packed(res.size()*inverse_packed_output_ints);
        if(!res.empty())std::memcpy(packed.data(),res.data(),res.size()*sizeof(IntraSparseResult));
        return finish_numeric(std::move(draft),packed,InverseResultMode::packed_reconstruction);
    }
    std::vector<int> output(draft.pending.size()*inverse_output_ints);
    for(size_t i=0;i<draft.pending.size();++i)
        need(alg.inverse(input.data()+i*inverse_input_ints,output.data()+i*inverse_output_ints,1,alg.cpu)==0,"inverse ABI");
    return finish_numeric(std::move(draft),output);
}
std::vector<Candidate> bind_numeric(const Numeric& z,int n,int p,int x,int y,const gav1_rate_profile* profile){
    std::vector<Candidate> cs;cs.reserve(z.choices.size());
    for(auto& v:z.choices){Candidate c;c.recon=v.recon;c.dc=z.dc;c.sse_dc=z.anchor_sse;c.sse=v.sse;coeff_rows(c,v.q,n,p,x,y,profile);cs.push_back(std::move(c));}
    return cs;
}
struct Frame {
    int w,h,vh;bool diagnostic;Alg& alg;gav1_frame_view src{};std::array<Bytes,3> out;std::vector<Cell> cells;Rows rows;KeyOutput result;
    double committed_rate_bits{};
    bool budgeted()const{return native_qindex()==8||native_qindex()==32;}
    double sb_lambda()const{
        if(!budgeted())return 0;
        const double target=0.9*8*((w==640?12500:50000)-512);
        const double count=(w/64)*(h/64);
        const double pressure=result.sb?committed_rate_bits*count/(target*result.sb):1;
        // Short SD rasters have fewer feedback opportunities; start with a
        // stronger existing RD weight, still using the requested Q tables.
        const double floor=selected_lambda(w==640?192:128);
        return std::max(selected_lambda(native_qindex()),floor*std::exp2(std::clamp(4*(pressure-1),0.0,6.0)));
    }
    void charge(const Rows& selected){if(budgeted())committed_rate_bits+=rate(selected);}
    bool intra_gpu{};const IntraSparseExecutor* sparse{};
    std::map<std::tuple<int,int,int,int>,IntraAnchorAnalysis> intra_cache;
    Frame(gav1_frame_view v,Alg& a,bool diag):w(v.padded_width),h(v.padded_height),vh(v.visible_height),diagnostic(diag),alg(a),src(v),cells(w/32*(h/32)){for(int p=0;p<3;p++)out[p].resize(v.bytes[p]);}
    Cell get(int x,int y)const{if(x<0||y<0||x>=w/32||y>=h/32)return {};return cells[y*(w/32)+x];}
    Bytes crop(int p,int x,int y,int n)const{Bytes b; b.reserve(n*n);for(int j=0;j<n;j++){auto z=src.plane[p]+(y+j)*src.stride[p]+x;b.insert(b.end(),z,z+n);}return b;}
    std::vector<Candidate> candidates(const Bytes&s,int pred,int n,int p,int x,int y,const gav1_rate_profile* profile){
        const auto* a=intra_gpu?&intra_cache.at({p,x*(p?16:32),y*(p?16:32),n}):nullptr;
        auto z=numeric(alg,s,Bytes(n*n,pred),n,pred,a,sparse);
        if(a)++result.native_region_reused;
        result.candidates+=z.proposals.size();result.ac+=z.ac;
        if(diagnostic)for(auto& [role,v]:z.proposals){auto& b=result.proposals;for(int a:{x,y,n,p,pred,role})put(b,a,4);for(int q:v)put(b,q,2);}
        return bind_numeric(z,n,p,x,y,profile);
    }
};
struct Trial {
    Frame& f;int bx,by;std::array<Cell,4> local{};std::array<Bytes,3> planes;Rows rows;uint64_t sse{};Bytes decisions;
    Trial(Frame& frame,int x,int y):f(frame),bx(x),by(y){for(int p=0;p<3;p++)planes[p].resize(p?1024:4096);}
    Cell cell(int x,int y)const{
        if(x>=2*bx&&x<2*bx+2&&y>=2*by&&y<2*by+2){auto c=local[(y-2*by)*2+x-2*bx];if(c.size)return c;}
        return f.get(x,y);
    }
    uint8_t edge(int p,int x,int y)const{
        int n=p?32:64,ox=bx*n,oy=by*n;
        if(x>=ox&&x<ox+n&&y>=oy&&y<oy+n){need(cell(x/(p?16:32),y/(p?16:32)).size,"uncommitted edge");return planes[p][(y-oy)*n+x-ox];}
        return f.out[p][y*(p?f.w/2:f.w)+x];
    }
    int pred(int p,int x,int y,int n)const{
        int total=0,count=0,vh=f.vh/(p?2:1);
        if(y)for(int i=0;i<n;i++){total+=edge(p,x+i,y-1);++count;}
        if(x)for(int i=0;i<n;i++){total+=edge(p,x-1,std::min(y+i,vh-1));++count;}
        return count?(total+count/2)/count:128;
    }
    const gav1_rate_profile* profile(int p,int x,int y,int size,const std::map<std::pair<int,int>,Ctx>* sub=nullptr){
        int k=size/32,step=p?16:32,vh=f.vh/(p?2:1);
        std::array<Ctx,2>a{},l{};uint8_t weights[4]{};
        auto get=[&](int u,int v){if(sub){auto it=sub->find({u,v});if(it!=sub->end())return it->second;}return cell(u,v).c[p];};
        for(int i=0;i<k;i++){a[i]=get(x+i,y-1);l[i]=get(x-1,y+i);weights[i]=step/4;weights[k+i]=std::min(step,vh-(y+i)*step)/4;}
        const gav1_rate_profile* z=nullptr;need(gav1_key_profile(p?size/2:size,p,sub!=nullptr,a.data(),l.data(),k,weights,&z)==GAV1_OK,"key profile");return z;
    }
    void part(int x,int y,int n,int s){auto a=cell(x,y-1),l=cell(x-1,y);int c=int(a.size&&a.size<n)+2*int(l.size&&l.size<n);partition(rows,x,y,n,c,s);}
    Candidate split_luma(int x,int y){
        Candidate r;r.recon.resize(4096);r.split=true;std::array<Candidate,4> parts;std::map<std::pair<int,int>,Ctx> local_ctx;Sum bits;
        for(int j=0;j<2;j++)for(int i=0;i<2;i++){
            int a=x+i,b=y+j,px=a*32,py=b*32,last=std::min(31,f.vh-py-1),sum=0,num=0;
            if(py)for(int k=0;k<32;k++){sum+=j?parts[i].recon[31*32+k]:edge(0,px+k,py-1);++num;}
            if(px)for(int k=0;k<32;k++){sum+=i?parts[j*2].recon[std::min(k,last)*32+31]:edge(0,px-1,py+std::min(k,last));++num;}
            int p=num?(sum+num/2)/num:128;
            auto cs=f.candidates(f.crop(0,px,py,32),p,32,0,a,b,profile(0,a,b,32,&local_ctx));
            auto it=std::min_element(cs.begin(),cs.end(),[](auto& u,auto& v){return score(u)<score(v);});auto& c=parts[j*2+i];c=std::move(*it);
            local_ctx[{a,b}]=c.ctx;r.sub[j*2+i]=c.ctx;r.nonzero|=c.nonzero;r.sse+=c.sse;r.sse_dc+=c.sse_dc;bits.add(c.bits);append(r.rows,c.rows);r.key.insert(r.key.end(),c.key.begin(),c.key.end());
            for(int z=0;z<32;z++)std::copy_n(c.recon.begin()+32*z,32,r.recon.begin()+(j*32+z)*64+i*32);
        }
        r.bits=bits.value();return r;
    }
    Rows header(int x,int y,int n,int sc,bool skip,bool split){
        Rows r;if(sc==0)sym(r,13,x,y,sc,skip,skip0);else if(sc==1)sym(r,13,x,y,sc,skip,skip1);else sym(r,13,x,y,sc,skip,skip2);
        sym(r,14,x,y,0,0,ymode);if(n==64)sym(r,15,x,y,0,0,uv64);else sym(r,15,x,y,0,0,uv32);
        int dc=int(cell(x,y-1).tx>=n)+int(cell(x-1,y).tx>=n);depth(r,x,y,n,dc,split);return r;
    }
    void leaf(int x,int y,int n){
        int k=n/32;int sc=cell(x,y-1).skip+cell(x-1,y).skip;std::array<std::vector<Candidate>,3> cs;
        for(int p=0;p<3;p++){int s=p?n/2:n,px=x*(p?16:32),py=y*(p?16:32);cs[p]=f.candidates(f.crop(p,px,py,s),pred(p,px,py,s),s,p,x,y,profile(p,x,y,n));if(p==0&&n==64)cs[0].push_back(split_luma(x,y));}
        std::array<size_t,3> best{};bool found=false;std::tuple<double,double,uint64_t,std::array<std::vector<int>,3>> bestscore;
        std::array<Rows,3> hdr{header(x,y,n,sc,false,false),header(x,y,n,sc,true,false),header(x,y,n,sc,false,true)};
        std::array<double,3> hr{rate(hdr[0]),rate(hdr[1]),rate(hdr[2])};
        for(size_t a=0;a<cs[0].size();a++)for(size_t b=0;b<cs[1].size();b++)for(size_t c=0;c<cs[2].size();c++){
            auto& u=cs[0][a];auto& v=cs[1][b];auto& z=cs[2][c];bool skip=!(u.nonzero||v.nonzero||z.nonzero);if(skip&&u.split)continue;
            Sum sum;sum.add(u.bits);sum.add(v.bits);sum.add(z.bits);double bits=hr[skip?1:u.split?2:0]+(skip?0:sum.value());auto s=u.sse+v.sse+z.sse;
            auto key=std::tuple(s+active_lambda()*bits,bits,s,std::array{u.key,v.key,z.key});
            if(!found||key<bestscore){found=true;bestscore=std::move(key);best={a,b,c};}
        }
        need(found,"leaf selection");auto& y0=cs[0][best[0]];bool skip=true;for(int p=0;p<3;p++)skip&=!cs[p][best[p]].nonzero;
        append(rows,hdr[skip?1:y0.split?2:0]);
        if(f.diagnostic){put(decisions,x,2);put(decisions,y,2);put(decisions,n,2);put(decisions,skip,1);}
        for(int p=0;p<3;p++){
            auto& c=cs[p][best[p]];if(!skip)append(rows,c.rows);sse+=c.sse;
            if(f.diagnostic){put(decisions,c.sse,8);put(decisions,c.sse_dc,8);put(decisions,c.split,1);put(decisions,c.dc,4);
            put(decisions,c.key.size(),2);for(auto q:c.key)put(decisions,q,2);}
            int full=p?32:64,s=p?n/2:n,ox=(x-2*bx)*full/2,oy=(y-2*by)*full/2;
            for(int j=0;j<s;j++)std::copy_n(c.recon.begin()+j*s,s,planes[p].begin()+(oy+j)*full+ox);
        }
        for(int j=0;j<k;j++)for(int i=0;i<k;i++){
            auto& c=local[(y-2*by+j)*2+x-2*bx+i];need(!c.size,"overlap");c.size=n;c.skip=skip;c.tx=y0.split?32:n;
            for(int p=0;p<3;p++)c.c[p]=skip?Ctx{}:cs[p][best[p]].ctx;
            if(y0.split)c.c[0]=y0.sub[j*2+i];
        }
    }
    void commit(){
        for(int j=0;j<2;j++)for(int i=0;i<2;i++){auto c=local[j*2+i];need(c.size,"incomplete SB");f.cells[(by*2+j)*(f.w/32)+bx*2+i]=c;}
        for(int p=0;p<3;p++){int n=p?32:64,w=p?f.w/2:f.w;for(int j=0;j<n;j++)std::copy_n(planes[p].begin()+j*n,n,f.out[p].begin()+(by*n+j)*w+bx*n);}
        f.charge(rows);append(f.rows,rows);
    }
};
struct Bits {Bytes b;unsigned n{};void add(unsigned k,uint64_t v){need(k<64&&v<(uint64_t(1)<<k),"bit field");for(unsigned i=k;i;i--){if(n%8==0)b.push_back(0);b.back()|=((v>>(i-1))&1)<<(7-n%8);++n;}}Bytes finish(size_t size=0){add(1,1);if(size){need(b.size()<=size,"header size");b.resize(size);}return b;}};
Bytes obu(int type,const Bytes& b){Bytes r{uint8_t((type<<3)|2)};size_t n=b.size();while(n>=128){r.push_back(128|(n&127));n>>=7;}r.push_back(n);r.insert(r.end(),b.begin(),b.end());return r;}
void cat(Bytes& a,const Bytes& b){a.insert(a.end(),b.begin(),b.end());}
Bytes sequence(int w,int h){
    bool hd=w==1920;int wb=hd?11:10,hb=hd?11:9;Bits b;
    b.add(3,0);b.add(1,0);b.add(1,0);b.add(1,1);b.add(32,1);b.add(32,9000);b.add(1,1);b.add(17,300);
    b.add(1,0);b.add(1,1);b.add(5,0);b.add(12,0);b.add(5,hd?8:1);if(hd)b.add(1,0);b.add(1,1);b.add(4,0);b.add(4,wb-1);b.add(4,hb-1);b.add(wb,w-1);b.add(hb,h-1);
    b.add(18,0);b.add(2,0);b.add(1,0);b.add(1,0);need(b.n==unsigned(163+wb+hb-16+hd),"sequence bits");return obu(1,b.finish());
}
Bytes key_header(){Bits b;for(auto [n,v]:std::array<std::pair<unsigned,unsigned>,21>{{{1,0},{2,0},{1,1},{1,1},{1,0},{1,0},{1,1},{1,0},{1,0},{8,native_qindex()},{1,0},{1,0},{1,0},{1,0},{1,0},{1,0},{6,0},{6,0},{3,0},{1,0},{1,1}}})b.add(n,v);b.add(1,1);need(b.n==42,"header bits");return obu(3,b.finish(160));}
Bytes inter_header(){
    Bits b;b.add(1,0);b.add(2,1);b.add(1,1);b.add(1,1);b.add(1,1);b.add(1,0);b.add(8,1);
    for(unsigned i=0;i<7;i++)b.add(3,i);
    b.add(1,0);b.add(1,0);b.add(1,0);b.add(2,0);b.add(1,0);b.add(1,1);b.add(1,0);b.add(1,0);b.add(8,native_qindex());
    b.add(6,0);b.add(6,0);b.add(6,0);b.add(3,0);b.add(1,0);b.add(1,1);b.add(1,0);b.add(1,1);b.add(7,0);
    return obu(3,b.finish(160));
}
// Callbacks borrow codec state only within the synchronous owner extent.
struct CallbackGate {
    const std::thread::id owner=std::this_thread::get_id();
    std::atomic<bool> failed{false};
    bool active=true; // owner-thread only
    bool running{},intra_ready=true;
    std::vector<bool> done,committed;
};
void run_sealed(const InterFrontierRunner& runner,InterFrontier frontier){
    auto gate=std::make_shared<CallbackGate>();
    gate->done.resize(frontier.tasks.size());gate->committed.resize(frontier.tasks.size());
    std::vector<InterStageTask> checked(frontier.tasks.begin(),frontier.tasks.end());
    const bool grouped=bool(frontier.numeric_group);
    gate->intra_ready=!frontier.intra_prepare;
    need(!frontier.intra_prepare||(!grouped&&!frontier.split_rd&&!frontier.finalization&&std::all_of(checked.begin(),checked.end(),[](const auto& t){return t.stage==InterStage::intra_rd;})),"intra preparation scope");
    for(size_t i=0;i<checked.size();++i){
        auto body=std::move(checked[i].run);
        const bool group_only=grouped&&checked[i].stage==InterStage::numeric;
        checked[i].run=[weak=std::weak_ptr<CallbackGate>(gate),i,body=std::move(body),group_only]{
            auto g=weak.lock();need(bool(g),"expired codec callback");
            if(g->owner!=std::this_thread::get_id()){
                g->failed=true;throw std::runtime_error("foreign codec callback");
            }
            if(!g->active||g->failed||g->running||!g->intra_ready||g->done[i]||group_only){
                g->failed=true;throw std::runtime_error("invalid codec callback");
            }
            g->running=true;
            try{body();g->done[i]=true;g->running=false;}
            catch(...){g->failed=true;g->running=false;throw;}
        };
        if(checked[i].commit){
            auto commit=std::move(checked[i].commit);
            checked[i].commit=[weak=std::weak_ptr<CallbackGate>(gate),i,commit=std::move(commit)]{
                auto g=weak.lock();need(bool(g),"expired codec commit");
                if(g->owner!=std::this_thread::get_id()){
                    g->failed=true;throw std::runtime_error("foreign codec commit");
                }
                if(!g->active||g->failed||g->running||!g->done[i]||g->committed[i]){
                    g->failed=true;throw std::runtime_error("invalid codec commit");
                }
                g->running=true;
                try{commit();g->committed[i]=true;g->running=false;}
                catch(...){g->failed=true;g->running=false;throw;}
            };
        }else gate->committed[i]=true;
    }
    if(grouped){
        std::vector<size_t> indices;
        for(size_t i=0;i<checked.size();++i)if(checked[i].stage==InterStage::numeric)indices.push_back(i);
        auto group=std::move(frontier.numeric_group);
        frontier.numeric_group=[weak=std::weak_ptr<CallbackGate>(gate),indices=std::move(indices),group=std::move(group)]{
            auto g=weak.lock();need(bool(g),"expired numeric group");
            if(g->owner!=std::this_thread::get_id()||!g->active||g->failed||g->running||indices.empty()||
                std::any_of(indices.begin(),indices.end(),[&](size_t i){return g->done[i];})){
                g->failed=true;throw std::runtime_error("invalid numeric group callback");
            }
            g->running=true;
            try{group();for(auto i:indices)g->done[i]=true;g->running=false;}
            catch(...){g->failed=true;g->running=false;throw;}
        };
    }
    if(frontier.intra_prepare){
        auto prepare=std::move(frontier.intra_prepare);
        frontier.intra_prepare=[weak=std::weak_ptr<CallbackGate>(gate),prepare=std::move(prepare)]{
            auto g=weak.lock();need(bool(g),"expired intra preparation");
            if(g->owner!=std::this_thread::get_id()||!g->active||g->failed||g->running||g->intra_ready){g->failed=true;throw std::runtime_error("invalid intra preparation");}
            g->running=true;try{prepare();g->intra_ready=true;g->running=false;}catch(...){g->failed=true;g->running=false;throw;}
        };
    }
    frontier.tasks=checked;
    try{runner(frontier);}catch(...){gate->active=false;throw;}
    gate->active=false;
    need(!gate->failed&&gate->intra_ready&&std::all_of(gate->done.begin(),gate->done.end(),[](bool b){return b;})&&
        std::all_of(gate->committed.begin(),gate->committed.end(),[](bool b){return b;}),"incomplete or failed codec frontier");
}
std::array<size_t,3> plane_extents(uint32_t w,uint32_t h){
    const size_t luma=size_t(w)*(h==1080?1088:h);
    return {luma,luma/4,luma/4};
}
std::vector<CodecBinding> plane_bindings(const gav1_frame_view& v,const gav1_frame_view* ref=nullptr){
    std::vector<CodecBinding> bindings;
    for(unsigned i=0;i<3;++i)bindings.push_back({CodecBuffer(unsigned(CodecBuffer::source_y)+i),v.bytes[i],0,{v.plane[i],v.bytes[i]},nullptr});
    if(ref)for(unsigned i=0;i<3;++i)bindings.push_back({CodecBuffer(unsigned(CodecBuffer::reference_y)+i),ref->bytes[i],0,{ref->plane[i],ref->bytes[i]},nullptr});
    return bindings;
}
// Same native frame creation/padding, now invoked by an actual declared
// body with exact visible inputs and exact padded output extents.
void prepare_frames(uint32_t w,uint32_t h,CodecBytes input,CodecBytes reference,bool inter,
    FrameOwner& owner,gav1_frame_view& view,FrameOwner& ref_owner,gav1_frame_view& ref,const InterFrontierRunner* runner){
    const auto ext=plane_extents(w,h);
    std::array<CodecBytes,6> outputs{};
    auto prepare=[&]{
        gav1_frame* raw=nullptr;
        need(gav1_frame_create(w,h,inter?1:0,input.data(),input.size(),&raw)==GAV1_OK,"frame input");
        owner.reset(raw);need(gav1_frame_get_view(raw,&view)==GAV1_OK,"frame view");
        if(inter){
            gav1_frame* r=nullptr;need(gav1_frame_create(w,h,0,reference.data(),reference.size(),&r)==GAV1_OK,"reference input");
            ref_owner.reset(r);need(gav1_frame_get_view(r,&ref)==GAV1_OK,"reference view");
        }
        for(unsigned i=0;i<3;++i){
            need(view.bytes[i]==ext[i],"source padded extent");outputs[i]={view.plane[i],view.bytes[i]};
            if(inter){need(ref.bytes[i]==ext[i],"reference padded extent");outputs[i+3]={ref.plane[i],ref.bytes[i]};}
        }
    };
    if(runner){
        std::vector<CodecBinding> bindings{{CodecBuffer::visible_source,input.size(),0,input,nullptr}};
        if(inter)bindings.push_back({CodecBuffer::visible_reference,reference.size(),0,reference,nullptr});
        for(unsigned i=0;i<(inter?6u:3u);++i)bindings.push_back({CodecBuffer(unsigned(CodecBuffer::source_y)+i),ext[i%3],1,{},&outputs[i]});
        std::array<InterStageTask,1> tasks{{{1,0,InterStage::prepare,1,prepare}}};
        run_sealed(*runner,{ext,inter?ext:std::array<size_t,3>{},tasks,false,bindings});
    }else prepare();
}
KeyOutput finish_frame(Frame& f,uint32_t w,uint32_t h,bool diagnostics,bool inter,bool retain_recon,
    const InterFrontierRunner* runner=nullptr,std::array<size_t,3> src={},std::array<size_t,3> ref={}){
    Bytes payload;KeyOutput result;unsigned phase=0;
    CodecBytes staged_recon_view{};
    auto entropy=[&]{
    need(phase==0,"entropy predecessor");
    std::vector<gav1_symbol> symbols;std::vector<uint16_t> cdfs;std::map<Cdf,uint32_t> offsets;
    for(auto& row:f.rows){auto [it,newone]=offsets.emplace(row.cdf,cdfs.size());if(newone)cdfs.insert(cdfs.end(),row.cdf.begin(),row.cdf.end());symbols.push_back({it->second,uint16_t(row.cdf.size()),uint16_t(row.s)});}
    need(symbols.size()>0&&symbols.size()<=f.result.sb*(inter?6977:3461),"symbol bound");payload.resize((15+13*symbols.size()+7)/8);std::vector<gav1_entropy_state> states(symbols.size());size_t written=0;
    need(gav1_entropy_encode(symbols.data(),symbols.size(),cdfs.data(),cdfs.size(),payload.data(),payload.size(),&written,states.data())==GAV1_OK,"entropy");payload.resize(written);
    auto& r=f.result.canonical;if(diagnostics){put(r,f.rows.size(),4);
    for(size_t i=0;i<f.rows.size();i++){auto& row=f.rows[i];auto z=states[i];for(int v:{row.field,row.x,row.y,row.p,row.ctx,row.s,row.ordinal,row.pos,row.level})put(r,v,4);put(r,row.cdf.size(),2);for(auto v:row.cdf)put(r,v,2);put(r,z.loaded_bits,4);put(r,z.range,2);put(r,z.replay_value,2);put(r,z.renorm,1);}}
    phase=1;};
    auto packet=[&]{need(phase==1,"packet predecessor");
    f.result.tile=obu(4,payload);f.result.packet=obu(2,{});if(!inter)cat(f.result.packet,sequence(w,h));auto kh=inter?inter_header():key_header();cat(f.result.packet,kh);cat(f.result.packet,f.result.tile);
    auto cap=w==640?12500u:50000u;if(f.result.packet.size()>cap)throw std::runtime_error("packet cap: q="+std::to_string(native_qindex())+" actual="+std::to_string(f.result.packet.size())+" cap="+std::to_string(cap));need(kh.size()+f.result.tile.size()>128,"related bytes");
    // Same conservative compression-ratio admission as reference.
    auto related=kh.size()+f.result.tile.size()-128;
    need(uint64_t(w)*h*15/8*(w==640?2:5)>=related*(w==640?5:22),"compression ratio");
    phase=2;};
    auto reconstruction=[&]{need(phase==2,"reconstruction predecessor");
    if(diagnostics||inter||retain_recon)for(int p=0;p<3;p++){size_t n=(p?w/2:w)*(p?h/2:h);f.result.visible_recon.insert(f.result.visible_recon.end(),f.out[p].begin(),f.out[p].begin()+n);}
    staged_recon_view=f.result.visible_recon;
    phase=3;};
    auto publication=[&]{need(phase==3,"publication predecessor");result=std::move(f.result);phase=4;};
    if(runner){
        const auto ordinal=f.result.sb+1,id=2*f.result.sb+1;
        std::array<InterStageTask,3> tasks{{
            {id,ordinal,InterStage::entropy,uint32_t(f.rows.size()),entropy},
            {id+1,ordinal,InterStage::packet,1,packet},
            {id+2,ordinal,InterStage::reconstruction,1,reconstruction}}};
        const size_t visible=size_t(w)*h*3/2;
        std::array<CodecBinding,1> recon_binding{{{CodecBuffer::staged_recon,visible,id+2,{},&staged_recon_view}}};
        run_sealed(*runner,{src,ref,tasks,true,recon_binding});
        // Packet length is data-dependent. Open a distinct sealed window
        // only after assembly; do not fabricate its extent in advance.
        // Host-mediated immutable publication has independent actual
        // backing, with both staged inputs live until the window returns.
        Bytes staged_packet=std::move(f.result.packet),staged_recon=std::move(f.result.visible_recon);
        CodecBytes published_packet{},published_recon{};
        auto publish=[&]{
            need(phase==3&&staged_recon.size()==visible&&!staged_packet.empty(),"staged frame");
            result=std::move(f.result);
            result.packet=staged_packet;result.visible_recon=staged_recon;
            published_packet=result.packet;published_recon=result.visible_recon;
            phase=4;
        };
        std::array<InterStageTask,1> commit{{{id+3,ordinal,InterStage::publication,1,publish}}};
        std::array<CodecBinding,4> bindings{{
            {CodecBuffer::staged_packet,staged_packet.size(),0,staged_packet,nullptr},
            {CodecBuffer::staged_recon,staged_recon.size(),0,staged_recon,nullptr},
            {CodecBuffer::committed_packet,staged_packet.size(),id+3,{},&published_packet},
            {CodecBuffer::committed_recon,visible,id+3,{},&published_recon}}};
        run_sealed(*runner,{src,ref,commit,false,bindings});
    }else{entropy();packet();reconstruction();publication();}
    need(phase==4,"frame publication incomplete");
    return result;
}

#include "inter_controller.inc"
}
static KeyOutput encode_key_impl(uint32_t w,uint32_t h,std::span<const uint8_t> input,const char* library,bool diagnostics,bool retain_recon,const InterFrontierRunner* runner,const IntraAnalysisExecutor* analysis=nullptr,const IntraSparseExecutor* sparse=nullptr){
    need(!analysis||runner,"intra provider scope");
    need(!sparse||(!runner&&!analysis),"sparse diagnostic not nested");
    need((w==640&&h==384)||(w==1920&&h==1080),"key geometry");
    FrameOwner owner,unused;gav1_frame_view view{},unused_view{};
    prepare_frames(w,h,input,{},false,owner,view,unused,unused_view,runner);
    Alg a(library);Frame f(view,a,diagnostics);f.sparse=sparse;
    auto intra=[&](int bx,int by){
        RdScope rd(f.sb_lambda());
        Trial none(f,bx,by),split(f,bx,by);int x=2*bx,y=2*by;none.part(x,y,64,0);none.leaf(x,y,64);
        double b0=rate(none.rows);auto c0=std::tuple(none.sse+active_lambda()*b0,b0,none.sse,0);
        bool partial=(by+1)*64>f.vh,chosen=false;double b1=0;uint64_t s1=0;
        if(!partial){split.part(x,y,64,3);for(int j=0;j<2;j++)for(int i=0;i<2;i++){split.part(x+i,y+j,32,0);split.leaf(x+i,y+j,32);}b1=rate(split.rows);s1=split.sse;chosen=std::tuple(s1+active_lambda()*b1,b1,s1,1)<c0;}
        auto& t=chosen?split:none;auto& r=f.result.canonical;if(diagnostics){put(r,bx,2);put(r,by,2);put(r,!partial?2:1,1);put(r,chosen,1);
        f64(r,std::get<0>(c0));f64(r,b0);put(r,none.sse,8);if(!partial){f64(r,s1+active_lambda()*b1);f64(r,b1);put(r,s1,8);}
        // Selected leaf identity and numeric decisions.
        put(r,t.decisions.size(),4);cat(r,t.decisions);}t.commit();++f.result.sb;
    }
    ;
    const std::array<size_t,3> src{view.bytes[0],view.bytes[1],view.bytes[2]};
    if(runner){
        const size_t cols=f.w/64,count=cols*(f.h/64);
        for(size_t first=0;first<count;first+=4){
            std::vector<InterStageTask> tasks;
            const size_t n=std::min<size_t>(4,count-first);
            for(size_t i=0;i<n;++i){const auto ordinal=first+i+1;
                tasks.push_back({ordinal,ordinal,InterStage::intra_rd,1,[&,ordinal]{
                    need(f.result.sb+1==ordinal,"intra raster predecessor");
                    intra(int((ordinal-1)%cols),int((ordinal-1)/cols));}});
            }
            std::function<void()> prepare;
            if(analysis)prepare=[&]{
                using Key=std::tuple<int,int,int,int>;std::set<Key> keys;
                for(size_t i=0;i<n;++i){
                    const int bx=(first+i)%cols,by=(first+i)/cols;
                    keys.emplace(0,bx*64,by*64,64);
                    for(int p=1;p<3;++p)keys.emplace(p,bx*32,by*32,32);
                    for(int y=0;y<2;++y)for(int x=0;x<2;++x){
                        keys.emplace(0,bx*64+x*32,by*64+y*32,32);
                        if((by+1)*64<=f.vh)for(int p=1;p<3;++p)keys.emplace(p,bx*32+x*16,by*32+y*16,16);
                    }
                }
                std::vector<InverseRegion> regions;
                for(auto [p,x,y,n]:keys)regions.push_back({unsigned(p),unsigned(x),unsigned(y),unsigned(n)});
                auto values=(*analysis)(regions);need(values.size()==keys.size(),"intra analysis count");
                f.intra_cache.clear();size_t j=0;
                for(auto key:keys)f.intra_cache.emplace(key,std::move(values[j++]));
                f.intra_gpu=true;f.result.native_unique+=keys.size();
            };
            auto bindings=plane_bindings(view);
            run_sealed(*runner,{src,{},tasks,false,bindings,false,{},std::move(prepare)});
            need(f.result.sb==first+n,"incomplete intra frontier");
        }
    }else for(int by=0;by<f.h/64;by++)for(int bx=0;bx<f.w/64;bx++)intra(bx,by);
    return finish_frame(f,w,h,diagnostics,false,retain_recon,runner,src);
}
KeyOutput encode_key(uint32_t w,uint32_t h,std::span<const uint8_t> input,const char* library,bool diagnostics,bool retain_recon){
    return encode_key_impl(w,h,input,library,diagnostics,retain_recon,nullptr);
}
KeyOutput encode_key_sparse_diagnostic(uint32_t w,uint32_t h,std::span<const uint8_t> input,const char* library,const IntraSparseExecutor& sparse,bool diagnostics){
    need(bool(sparse),"sparse executor required");
    return encode_key_impl(w,h,input,library,diagnostics,true,nullptr,nullptr,&sparse);
}
KeyOutput encode_key_declared(uint32_t w,uint32_t h,std::span<const uint8_t> input,const char* library,const InterFrontierRunner& runner,bool diagnostics,const IntraAnalysisExecutor& analysis){
    need(bool(runner),"declared runner required");
    return encode_key_impl(w,h,input,library,diagnostics,true,&runner,analysis?&analysis:nullptr);
}

static KeyOutput encode_global_p_impl(uint32_t w,uint32_t h,std::span<const uint8_t> input,std::span<const uint8_t> reference,const char* library,bool diagnostics,bool continuous,const InterFrontierRunner* runner,bool split_rd=false,const InverseBatchExecutor* inverse_batch=nullptr,InverseResultMode result_mode=InverseResultMode::full,unsigned numeric_window=0,const NumericBatchExecutor* numeric_batch=nullptr){
    need(!numeric_window||(runner&&split_rd&&(inverse_batch||numeric_batch)&&(numeric_window==2||numeric_window==4||(numeric_batch&&numeric_window==8))),"grouped numeric scope");
    need(!numeric_batch||(numeric_window&&!inverse_batch),"native numeric provider scope");
    need((w==640&&h==384)||(w==1920&&h==1080),"inter geometry");
    FrameOwner owner,ref_owner;gav1_frame_view view{},ref{};
    prepare_frames(w,h,input,reference,true,owner,view,ref_owner,ref,runner);
    Alg a(library);Frame f(view,a,diagnostics);
    int cols=f.w/64,rows=f.h/64;
    if(runner){
        const size_t count=size_t(cols)*rows;
        // V01 default retains four; V02 actual split path bounds two.
        const size_t slots=numeric_window?numeric_window:split_rd?2:4;
        for(size_t first=0;first<count;first+=slots){
            const size_t n=std::min(slots,count-first);
            std::array<std::unique_ptr<PreparedSB>,8> data;
            std::array<std::unique_ptr<SelectedInter>,8> selected;
            size_t live=0,payload_bytes=0;
            std::array<bool,8> ready{},done{};
            size_t next=0;
            std::vector<InterStageTask> tasks;tasks.reserve(2*n);
            auto publish_numeric=[&](size_t i){
                payload_bytes+=data[i]->bytes;++live;++f.result.declared_created;
                f.result.declared_peak_live=std::max<uint64_t>(f.result.declared_peak_live,live);
                f.result.declared_peak_payload=std::max<uint64_t>(f.result.declared_peak_payload,payload_bytes);
                need(live<=slots&&payload_bytes<=slots*512*1024,"live payload envelope");ready[i]=true;
            };
            for(size_t i=0;i<n;++i){
                size_t ordinal=first+i+1;int bx=int((ordinal-1)%cols),by=int((ordinal-1)/cols);
                tasks.push_back({2*ordinal-1,ordinal,InterStage::numeric,uint32_t((by+1)*64<=f.vh?35:7),
                    [&,i,bx,by]{need(!ready[i]&&!done[i],"duplicate numeric");data[i]=std::make_unique<PreparedSB>();precompute(*data[i],f,ref,bx,by,inverse_batch,result_mode);
                        publish_numeric(i);}});
                auto select=[&,i,bx,by]{
                    need(ready[i]&&!done[i]&&!selected[i]&&next==i&&f.result.sb==first+i,"RD predecessor");
                    const auto before=data[i]->bytes;selected[i]=select_sb(f,ref,*data[i],bx,by);
                    payload_bytes=payload_bytes-before+data[i]->bytes;
                    f.result.declared_peak_payload=std::max<uint64_t>(f.result.declared_peak_payload,payload_bytes);
                    need(payload_bytes<=slots*512*1024,"conditional live payload envelope");
                    need(f.result.sb==first+i,"RD must not commit");
                };
                auto commit=[&,i]{
                    need(ready[i]&&!done[i]&&selected[i]&&next==i&&f.result.sb==first+i,"normative RD commit predecessor");
                    commit_sb(f,*data[i],*selected[i]);selected[i].reset();
                    payload_bytes-=data[i]->bytes;data[i].reset();--live;++f.result.declared_retired;done[i]=true;++next;
                };
                if(split_rd)tasks.push_back({2*ordinal,ordinal,InterStage::rd_context,1,select,commit});
                else tasks.push_back({2*ordinal,ordinal,InterStage::rd_context,1,[select,commit]{select();commit();}});
            }
            std::function<void()> group;
            if(numeric_window)group=[&]{
                if(numeric_batch){
                    std::array<std::vector<WorkKey>,8> keys;
                    std::vector<InverseRegion> regions;
                    std::map<RegionKey,size_t> unique;
                    std::vector<size_t> uses,indices;
                    for(size_t i=0;i<n;++i){
                        need(!ready[i]&&!done[i]&&!data[i],"duplicate native numeric");
                        data[i]=std::make_unique<PreparedSB>();
                        const auto ordinal=first+i;
                        keys[i]=mandatory_keys(f,int(ordinal%cols),int(ordinal/cols));
                        for(auto& key:keys[i]){
                            auto [rx,ry,root,p,x,y,size]=key;(void)rx;(void)ry;(void)root;
                            auto [it,added]=unique.try_emplace(physical_region(key),regions.size());
                            if(added){regions.push_back({unsigned(p),unsigned(x),unsigned(y),unsigned(size)});uses.push_back(0);}
                            ++uses[it->second];indices.push_back(it->second);
                            data[i]->region_index.try_emplace(physical_region(key),key);
                        }
                    }
                    auto values=(*numeric_batch)(regions);
                    need(values.size()==regions.size(),"native numeric result count");
                    f.result.native_unique+=regions.size();f.result.native_region_reused+=indices.size()-regions.size();
                    size_t j=0;
                    for(size_t i=0;i<n;++i){
                        for(auto& key:keys[i]){
                            auto index=indices[j++];need(uses[index]>0,"numeric region fanout");
                            if(--uses[index])publish_numeric_value(*data[i],key,values[index]);
                            else publish_numeric_value(*data[i],key,std::move(values[index]));
                        }
                        need(data[i]->precomputed<=35&&data[i]->bytes<=512*1024,"native SB payload");
                        publish_numeric(i);
                    }
                    return;
                }
                std::vector<int> wire;
                std::vector<InverseRegion> regions;
                std::array<NumericDrafts,4> drafts;
                for(size_t i=0;i<n;++i){
                    need(!ready[i]&&!done[i]&&!data[i],"duplicate grouped numeric");
                    data[i]=std::make_unique<PreparedSB>();
                    const auto ordinal=first+i;
                    collect_numeric(*data[i],f,ref,int(ordinal%cols),int(ordinal/cols),true,drafts[i],wire,regions);
                }
                const auto blocks=wire.size()/inverse_input_ints;
                need(wire.size()%inverse_input_ints==0&&blocks<=n*inverse_batch_limit&&blocks<=inverse_group_limit,"joint inverse extent");
                std::vector<int> output(blocks*inverse_result_ints(result_mode));
                need(regions.size()==blocks,"group region count");
                if(blocks)(*inverse_batch)(wire,output,unsigned(blocks),regions);
                for(size_t i=0;i<n;++i){finish_precompute(*data[i],drafts[i],output,result_mode);publish_numeric(i);}
            };
            auto bindings=plane_bindings(view,&ref);
            run_sealed(*runner,{{view.bytes[0],view.bytes[1],view.bytes[2]},{ref.bytes[0],ref.bytes[1],ref.bytes[2]},tasks,false,bindings,split_rd,std::move(group)});
            need(next==n&&f.result.sb==first+n&&!live&&!payload_bytes,"incomplete declared frontier");
        }
    }else if(continuous){
        size_t bytes=view.bytes[0]+view.bytes[1]+view.bytes[2];Residency registry(2,{2*bytes,0,0});
        auto source=registry.reserve({1,1,1,1},Location::host,bytes,1);auto published=registry.reserve({1,0,2,1},Location::host,bytes,2);
        registry.publish(source,1);registry.publish(published,2);
        // One worker on the admitted CPU. In-flight slots preserve the
        // future provider boundary; no CPU scaling or DMA claim.
        Continuous pipeline(1,4,4*512*1024);
        try{
            for(int by=0;by<rows;by++)for(int bx=0;bx<cols;bx++){
                auto id=uint64_t(by*cols+bx+1);
                while(pipeline.stats().admitted-pipeline.stats().committed>=4)need(pipeline.progress(true),"capacity progress");
                auto d=std::make_shared<PreparedSB>();
                registry.begin_read(source,id);registry.begin_read(published,id);
                Job job{{},512*1024,[&,bx,by,d]{precompute(*d,f,ref,bx,by);},[&,bx,by,id,d]{consume_sb(f,ref,*d,bx,by);registry.end_read(source,id);registry.end_read(published,id);}};
                uint64_t ticket=0;need(pipeline.submit(std::move(job),ticket)&&ticket==id,"SB submit");
            }
            pipeline.drain();registry.retire(source);registry.retire(published);
        }catch(...){pipeline.cancel();registry.poison();throw;}
        auto s=pipeline.stats();need(s.committed==uint64_t(rows*cols)&&registry.live()==0,"actual retirement");
        f.result.runtime_jobs=s.committed;f.result.runtime_peak=s.peak_live;f.result.runtime_bytes=s.peak_bytes;f.result.registered_bytes=2*bytes;
    }else for(int by=0;by<rows;by++)for(int bx=0;bx<cols;bx++){PreparedSB data;precompute(data,f,ref,bx,by);consume_sb(f,ref,data,bx,by);}
    return finish_frame(f,w,h,diagnostics,true,true,runner,{view.bytes[0],view.bytes[1],view.bytes[2]},{ref.bytes[0],ref.bytes[1],ref.bytes[2]});
}
NativeNumericTables native_numeric_tables(){
    NativeNumericTables out;
    for(int n:{16,32,64}){
        const auto t=tables(n);const auto& levels=inter_levels(n);
        out.levels.push_back(int(levels.size()));
        for(auto [r,q]:levels){out.levels.push_back(r);out.levels.push_back(q);}
        out.levels.resize(out.levels.size()+4095-(1+2*levels.size()),0);
        out.bases.insert(out.bases.end(),t.basis,t.basis+15*n*n);
        out.norms.insert(out.norms.end(),t.norm,t.norm+15);
    }
    return out;
}
KeyOutput encode_global_p(uint32_t w,uint32_t h,std::span<const uint8_t> input,std::span<const uint8_t> reference,const char* library,bool diagnostics,bool continuous){
    return encode_global_p_impl(w,h,input,reference,library,diagnostics,continuous,nullptr);
}
KeyOutput encode_global_p_declared(uint32_t w,uint32_t h,std::span<const uint8_t> input,std::span<const uint8_t> reference,const char* library,const InterFrontierRunner& runner,bool diagnostics,bool split_rd,const InverseBatchExecutor& inverse_batch,InverseResultMode result_mode,unsigned numeric_window,const NumericBatchExecutor& numeric_batch){
    need(bool(runner)&&(!inverse_batch||split_rd)&&(!numeric_batch||split_rd),"declared runner required or inverse batch scope");
    return encode_global_p_impl(w,h,input,reference,library,diagnostics,false,&runner,split_rd,inverse_batch?&inverse_batch:nullptr,result_mode,numeric_window,numeric_batch?&numeric_batch:nullptr);
}
}
