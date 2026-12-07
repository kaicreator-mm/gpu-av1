#include "gav1/key_encoder.hpp"
#include "gav1/cuda_provider.hpp"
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
#include <sched.h>
#include <stdexcept>
#include <tuple>
#include <limits>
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
struct Candidate {std::shared_ptr<ResidentBatch> retained;uint32_t retained_index{};Bytes recon;Rows rows;std::vector<int> key;Ctx ctx{};std::array<Ctx,4> sub{};std::map<std::pair<int,int>,SmallCell> tree_grid;Rows tree_rows;bool split{},nonzero{};uint64_t sse{},sse_dc{};double bits{};int dc{};};
auto score(const Candidate& c){return std::tuple(c.sse+lambda_rd*c.bits,c.bits,c.sse,c.key);}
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
Tables tables(int n){if(n==16)return {levels16,basis16,norm16};if(n==32)return {levels32,basis32,norm32};need(n==64,"TX size");return {levels64,basis64,norm64};}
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
// Research-only owner-thread placement witness. No production policy or
// throughput claim; at most 32 actual inter groups use CUDA.
struct L2Probe {
    CudaFrontier gpu;
    Continuous pipe{1,2,2*1024*1024};
    uint64_t groups{},candidates{};
    explicit L2Probe(const char* cubin):gpu(cubin){}
    std::vector<gav1_score_result> score_group(const Bytes& s,const Bytes& p,int n,
                                    const std::vector<std::array<int,16>>& acs) {
        gav1_score_group g{};g.count=acs.size();g.qindex=208;
        g.source=s.data();g.prediction=p.data();g.pixels=s.size();
        for(size_t j=0;j<acs.size();++j){
            auto& c=g.coeff[j];c.tx_size=n;
            for(int i=0;i<16;i++){c.scan[i]=acs[j][i];if(c.scan[i])c.eob=i+1;}
            need(c.eob>=2,"L2 AC domain");
        }
        auto batch=gpu.reserve(std::span(&g,1));need(bool(batch.event),"L2 reservation");
        uint64_t t=0;bool committed=false;
        Job job{{},batch.input_bytes+batch.output_bytes+acs.size()*sizeof(gav1_score_result),{},
                [&]{committed=true;},batch.event};
        need(pipe.submit(std::move(job),t),"L2 submit");
        pipe.drain();need(committed&&batch.results->size()==acs.size(),"L2 result completion");
        ++groups;candidates+=acs.size();return std::move(*batch.results);
    }
};
thread_local L2Probe* l2_probe=nullptr;
// H2 isolated witness: score two actual root chroma groups, retain
// slots across contextual RD, reserve one event credit for release.
// No other external work is admitted while these retained slots live.
struct L2Retain {
    CudaFrontier gpu;
    Continuous release_pipe{1,1,2*1024*1024};
    uint64_t groups{},candidates{},gathered{},committed{},gather_bytes{},pressure{},bad_select{},live_close{};
    explicit L2Retain(const char* cubin,uint32_t w,uint32_t h,
        std::span<const uint8_t> src,std::span<const uint8_t> ref):gpu(cubin,w,h,src,ref){}
    void complete(const std::shared_ptr<ExternalEvent>& event,size_t bytes){
        uint64_t t=0;bool committed_event=false;
        Job j{{},bytes,{},[&]{committed_event=true;},event};
        need(release_pipe.submit(std::move(j),t),"H2 reserved event credit");
        release_pipe.drain();need(committed_event,"H2 event completion");
    }
    std::shared_ptr<ResidentBatch> score_group(ResidentGroup desc,const std::vector<std::array<int,16>>& acs,int n){
        desc.count=acs.size();desc.qindex=208;
        for(size_t j=0;j<acs.size();j++){
            auto& c=desc.coeff[j];c.tx_size=n;
            for(int i=0;i<16;i++){c.scan[i]=acs[j][i];if(c.scan[i])c.eob=i+1;}
            need(c.eob>=2,"H2 AC domain");
        }
        auto b=gpu.reserve_resident(std::span(&desc,1));need(bool(b),"H2 retained reservation");
        complete(b,8192);
        need(b->summaries().size()==acs.size(),"H2 summary identity");
        if(!pressure&&gpu.stats().peak_reserved==2){
            need(!gpu.reserve_resident(std::span(&desc,1)),"H2 third slot must reject");
            ++pressure;bool rejected=false;
            try{gpu.close();}catch(const std::exception&){rejected=true;}
            need(rejected&&!gpu.stats().poisoned,"H2 live close rejection");++live_close;
        }
        if(!bad_select){
            uint32_t bad=desc.count;bool rejected=false;
            try{b->select(std::span(&bad,1));}catch(const std::exception&){rejected=true;}
            need(rejected&&!gpu.stats().poisoned,"H2 invalid selection rejection");++bad_select;
        }
        ++groups;candidates+=acs.size();return b;
    }
    void gather(Candidate& c){
        need(bool(c.retained)&&c.recon.empty(),"H2 selected candidate");
        auto chosen=c.retained_index;auto batch=c.retained->select(std::span(&chosen,1));
        complete(batch.event,8192);
        need(batch.results->size()==1,"H2 gather count");
        const auto& v=batch.results->front();
        need(!v.error&&v.sse==c.sse&&v.pixels>0&&v.pixels<=4096,"H2 gathered identity");
        c.recon.assign(v.recon,v.recon+v.pixels);++gathered;gather_bytes+=v.pixels;
        c.retained.reset();
    }
};
thread_local L2Retain* l2_retain=nullptr;

struct NumericChoice {std::array<int,16> q{};Bytes recon;uint64_t sse{};std::shared_ptr<ResidentBatch> retained;uint32_t retained_index{};};
struct Numeric {
    std::shared_ptr<ResidentBatch> retained; // retain until this root trial consumes/seals
    std::vector<NumericChoice> choices;
    std::vector<std::pair<int,std::array<int,16>>> proposals;
    uint64_t ac{},anchor_sse{};int dc{};
};
const std::vector<std::pair<int,int>>& inter_levels(int n){
    static const auto all=[]{
        std::array<std::vector<std::pair<int,int>>,3> r;
        for(int i=0;i<3;i++){int n=16<<i;auto t=tables(n);std::map<int,int> best;
            for(int q=-1023;q<=1023;q++){int v=t.levels[q+1023];auto j=best.find(v);if(j==best.end()||std::pair(std::abs(q),q)<std::pair(std::abs(j->second),j->second))best[v]=q;}
            r[i].assign(best.begin(),best.end());
        }return r;
    }();need(n==16||n==32||n==64,"inter levels");return all[n==16?0:n==32?1:2];
}
Numeric numeric(const Alg& alg,const Bytes&s,const Bytes& prediction,int n,int intra,const ResidentGroup* resident=nullptr){
    auto t=tables(n);Numeric z;NumericChoice base;base.recon.resize(n*n);int q=0;int64_t err=0;
    std::array<int,16> full{},anchor{},shortq{},zero{};
    need(s.size()==size_t(n*n)&&prediction.size()==s.size(),"numeric shape");
    if(intra>=0)need(alg.anchor(n,s.data(),intra,t.levels,t.basis,t.norm,&q,&err,base.recon.data(),full.data()+1)==0,"intra anchor");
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
    auto previous=anchor;
    std::vector<std::array<int,16>> acs;
    for(auto& v:{shortq,full}){
        if(v==anchor||v==previous)continue;
        previous=v;acs.push_back(v);
    }
    if(resident&&l2_retain&&!acs.empty()&&l2_retain->groups<16)
        z.retained=l2_retain->score_group(*resident,acs,n);
    std::vector<gav1_score_result> gpu_results;
    if(intra<0&&l2_probe&&l2_probe->groups<32&&!acs.empty())
        gpu_results=l2_probe->score_group(s,prediction,n,acs);
    for(size_t j=0;j<acs.size();j++){
        auto& v=acs[j];z.proposals.push_back({1,v});NumericChoice c;c.q=v;c.recon.resize(n*n);
        need(std::all_of(v.begin()+1,v.end(),[](int a){return a>=-63&&a<=63;}),"AC proposal domain");
        ++z.ac;
        if(z.retained){
            auto r=z.retained->summaries()[j];
            if(r.error)continue;
            need(r.pixels==uint32_t(n*n),"H2 summary pixels");
            c.sse=r.sse;
            if(c.sse<=uint64_t(err)){c.recon.clear();c.retained=z.retained;c.retained_index=j;z.choices.push_back(std::move(c));}
            continue;
        }
        if(!gpu_results.empty()){
            const auto& r=gpu_results[j];
            if(r.error)continue; // same qualified arithmetic rejection path
            need(r.pixels==uint32_t(n*n),"L2 pixels");
            std::copy_n(r.recon,n*n,c.recon.begin());
            c.sse=error(s,c.recon);need(c.sse==r.sse,"L2 SSE identity");
            if(c.sse<=uint64_t(err))z.choices.push_back(std::move(c));
            continue;
        }
        std::array<int,5123> in{};std::array<int,9218> o{};in[0]=n;in[1]=208;
        int stride=std::min(n,32);for(int i=0;i<16;i++)in[3+scan32[i]/32*stride+scan32[i]%32]=v[i];
        std::copy(prediction.begin(),prediction.end(),in.begin()+1027);
        need(alg.inverse(in.data(),o.data(),1,alg.cpu)==0&&o[0]==0&&o[1]>=0,"inverse ABI");
        if(o[1]){int axis=(o[1]-1)/(64*4096),a=(o[1]-1)%(64*4096),vec=a/4096,stage=(a%4096-1)/128;need(a%4096>0&&axis<2&&vec<n&&stage>=2&&stage<=31,"inverse arithmetic failure identity");continue;}
        for(int k=0;k<stride*stride;k++)need(o[2+k]>=-32768&&o[2+k]<=32767,"dequant range");
        for(int k=0;k<n*n;k++){int a=o[5122+k];need(a>=0&&a<=255&&o[1026+k]>=-16384&&o[1026+k]<=16383,"inverse range");c.recon[k]=a;}
        c.sse=error(s,c.recon);if(c.sse<=uint64_t(err))z.choices.push_back(std::move(c));
    }
    if(std::none_of(z.choices.begin(),z.choices.end(),[](auto& c){return c.q==std::array<int,16>{};})){
        z.proposals.push_back({2,zero});z.choices.push_back({zero,prediction,error(s,prediction)});
    }
    return z;
}
std::vector<Candidate> bind_numeric(const Numeric& z,int n,int p,int x,int y,const gav1_rate_profile* profile){
    std::vector<Candidate> cs;cs.reserve(z.choices.size());
    for(auto& v:z.choices){Candidate c;c.recon=v.recon;c.retained=v.retained;c.retained_index=v.retained_index;c.dc=z.dc;c.sse_dc=z.anchor_sse;c.sse=v.sse;coeff_rows(c,v.q,n,p,x,y,profile);cs.push_back(std::move(c));}
    return cs;
}
struct Frame {
    int w,h,vh;bool diagnostic;Alg& alg;gav1_frame_view src{};std::array<Bytes,3> out;std::vector<Cell> cells;Rows rows;KeyOutput result;
    Frame(gav1_frame_view v,Alg& a,bool diag):w(v.padded_width),h(v.padded_height),vh(v.visible_height),diagnostic(diag),alg(a),src(v),cells(w/32*(h/32)){for(int p=0;p<3;p++)out[p].resize(v.bytes[p]);}
    Cell get(int x,int y)const{if(x<0||y<0||x>=w/32||y>=h/32)return {};return cells[y*(w/32)+x];}
    Bytes crop(int p,int x,int y,int n)const{Bytes b; b.reserve(n*n);for(int j=0;j<n;j++){auto z=src.plane[p]+(y+j)*src.stride[p]+x;b.insert(b.end(),z,z+n);}return b;}
    std::vector<Candidate> candidates(const Bytes&s,int pred,int n,int p,int x,int y,const gav1_rate_profile* profile){
        auto z=numeric(alg,s,Bytes(n*n,pred),n,pred);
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
            auto key=std::tuple(s+lambda_rd*bits,bits,s,std::array{u.key,v.key,z.key});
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
        append(f.rows,rows);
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
Bytes key_header(){Bits b;for(auto [n,v]:std::array<std::pair<unsigned,unsigned>,21>{{{1,0},{2,0},{1,1},{1,1},{1,0},{1,0},{1,1},{1,0},{1,0},{8,208},{1,0},{1,0},{1,0},{1,0},{1,0},{1,0},{6,0},{6,0},{3,0},{1,0},{1,1}}})b.add(n,v);b.add(1,1);need(b.n==42,"header bits");return obu(3,b.finish(160));}
Bytes inter_header(){
    Bits b;b.add(1,0);b.add(2,1);b.add(1,1);b.add(1,1);b.add(1,1);b.add(1,0);b.add(8,1);
    for(unsigned i=0;i<7;i++)b.add(3,i);
    b.add(1,0);b.add(1,0);b.add(1,0);b.add(2,0);b.add(1,0);b.add(1,1);b.add(1,0);b.add(1,0);b.add(8,208);
    b.add(6,0);b.add(6,0);b.add(6,0);b.add(3,0);b.add(1,0);b.add(1,1);b.add(1,0);b.add(1,1);b.add(7,0);
    return obu(3,b.finish(160));
}
KeyOutput finish_frame(Frame& f,uint32_t w,uint32_t h,bool diagnostics,bool inter,bool retain_recon){
    std::vector<gav1_symbol> symbols;std::vector<uint16_t> cdfs;std::map<Cdf,uint32_t> offsets;
    for(auto& row:f.rows){auto [it,newone]=offsets.emplace(row.cdf,cdfs.size());if(newone)cdfs.insert(cdfs.end(),row.cdf.begin(),row.cdf.end());symbols.push_back({it->second,uint16_t(row.cdf.size()),uint16_t(row.s)});}
    need(symbols.size()>0&&symbols.size()<=f.result.sb*(inter?6977:3461),"symbol bound");Bytes payload((15+13*symbols.size()+7)/8);std::vector<gav1_entropy_state> states(symbols.size());size_t written=0;
    need(gav1_entropy_encode(symbols.data(),symbols.size(),cdfs.data(),cdfs.size(),payload.data(),payload.size(),&written,states.data())==GAV1_OK,"entropy");payload.resize(written);
    auto& r=f.result.canonical;if(diagnostics){put(r,f.rows.size(),4);
    for(size_t i=0;i<f.rows.size();i++){auto& row=f.rows[i];auto z=states[i];for(int v:{row.field,row.x,row.y,row.p,row.ctx,row.s,row.ordinal,row.pos,row.level})put(r,v,4);put(r,row.cdf.size(),2);for(auto v:row.cdf)put(r,v,2);put(r,z.loaded_bits,4);put(r,z.range,2);put(r,z.replay_value,2);put(r,z.renorm,1);}}
    f.result.tile=obu(4,payload);f.result.packet=obu(2,{});if(!inter)cat(f.result.packet,sequence(w,h));auto kh=inter?inter_header():key_header();cat(f.result.packet,kh);cat(f.result.packet,f.result.tile);
    auto cap=w==640?12500u:50000u;need(f.result.packet.size()<=cap,"packet cap");need(kh.size()+f.result.tile.size()>128,"related bytes");
    // Same conservative compression-ratio admission as reference.
    auto related=kh.size()+f.result.tile.size()-128;
    need(uint64_t(w)*h*15/8*(w==640?2:5)>=related*(w==640?5:22),"compression ratio");
    if(diagnostics||inter||retain_recon)for(int p=0;p<3;p++){size_t n=(p?w/2:w)*(p?h/2:h);f.result.visible_recon.insert(f.result.visible_recon.end(),f.out[p].begin(),f.out[p].begin()+n);}
    return std::move(f.result);
}

#include "inter_controller.inc"
}
KeyOutput encode_key(uint32_t w,uint32_t h,std::span<const uint8_t> input,const char* library,bool diagnostics,bool retain_recon){
    need((w==640&&h==384)||(w==1920&&h==1080),"key geometry");gav1_frame* raw=nullptr;
    need(gav1_frame_create(w,h,0,input.data(),input.size(),&raw)==GAV1_OK,"frame input");FrameOwner owner(raw);gav1_frame_view view{};need(gav1_frame_get_view(raw,&view)==GAV1_OK,"frame view");Alg a(library);Frame f(view,a,diagnostics);
    for(int by=0;by<f.h/64;by++)for(int bx=0;bx<f.w/64;bx++){
        Trial none(f,bx,by),split(f,bx,by);int x=2*bx,y=2*by;none.part(x,y,64,0);none.leaf(x,y,64);
        double b0=rate(none.rows);auto c0=std::tuple(none.sse+lambda_rd*b0,b0,none.sse,0);
        bool partial=(by+1)*64>f.vh,chosen=false;double b1=0;uint64_t s1=0;
        if(!partial){split.part(x,y,64,3);for(int j=0;j<2;j++)for(int i=0;i<2;i++){split.part(x+i,y+j,32,0);split.leaf(x+i,y+j,32);}b1=rate(split.rows);s1=split.sse;chosen=std::tuple(s1+lambda_rd*b1,b1,s1,1)<c0;}
        auto& t=chosen?split:none;auto& r=f.result.canonical;if(diagnostics){put(r,bx,2);put(r,by,2);put(r,!partial?2:1,1);put(r,chosen,1);
        f64(r,std::get<0>(c0));f64(r,b0);put(r,none.sse,8);if(!partial){f64(r,s1+lambda_rd*b1);f64(r,b1);put(r,s1,8);}
        // Selected leaf identity and numeric decisions.
        put(r,t.decisions.size(),4);cat(r,t.decisions);}t.commit();++f.result.sb;
    }
    return finish_frame(f,w,h,diagnostics,false,retain_recon);
}

KeyOutput encode_global_p(uint32_t w,uint32_t h,std::span<const uint8_t> input,std::span<const uint8_t> reference,const char* library,bool diagnostics,bool continuous){
    need((w==640&&h==384)||(w==1920&&h==1080),"inter geometry");
    gav1_frame* raw=nullptr;need(gav1_frame_create(w,h,1,input.data(),input.size(),&raw)==GAV1_OK,"source input");FrameOwner owner(raw);
    gav1_frame* r=nullptr;need(gav1_frame_create(w,h,0,reference.data(),reference.size(),&r)==GAV1_OK,"reference input");FrameOwner ref_owner(r);
    gav1_frame_view view{},ref{};need(gav1_frame_get_view(raw,&view)==GAV1_OK&&gav1_frame_get_view(r,&ref)==GAV1_OK,"frame views");Alg a(library);Frame f(view,a,diagnostics);
    int cols=f.w/64,rows=f.h/64;
    if(continuous){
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
    return finish_frame(f,w,h,diagnostics,true,true);
}
KeyOutput encode_global_p_l2_probe(uint32_t w,uint32_t h,std::span<const uint8_t> input,
    std::span<const uint8_t> reference,const char* library,const char* cubin,L2ProbeReport& report){
    need(!l2_probe,"nested L2 probe");L2Probe probe(cubin);l2_probe=&probe;
    KeyOutput result;
    try{result=encode_global_p(w,h,input,reference,library,true,false);}
    catch(...){l2_probe=nullptr;throw;}
    l2_probe=nullptr;probe.gpu.close();auto st=probe.gpu.stats();auto ps=probe.pipe.stats();
    need(probe.groups>0&&probe.groups<=32&&st.completed==probe.groups&&st.candidates==probe.candidates
         &&ps.external_completed==probe.groups&&st.context_destroyed&&!st.cleanup_errors,"L2 witness counts");
    report={probe.groups,probe.candidates,st.h2d,st.d2h,st.device_bytes,st.pinned_bytes,st.scratch_bound,st.context_destroyed};
    return result;
}

KeyOutput encode_global_p_l2_retained(uint32_t w,uint32_t h,std::span<const uint8_t> input,
    std::span<const uint8_t> reference,const char* library,const char* cubin,L2RetainReport& report){
    need(!l2_probe&&!l2_retain,"nested H2 probe");L2Retain probe(cubin,w,h,input,reference);l2_retain=&probe;
    KeyOutput result;
    try{result=encode_global_p(w,h,input,reference,library,true,false);}
    catch(...){l2_retain=nullptr;throw;}
    l2_retain=nullptr;probe.gpu.close();auto st=probe.gpu.stats();auto ps=probe.release_pipe.stats();
    need(probe.groups>0&&probe.groups<=16&&st.completed==probe.groups&&st.candidates==probe.candidates
         &&ps.external_completed==probe.groups+probe.gathered&&st.context_destroyed&&!st.cleanup_errors
         &&st.selected_candidates==probe.gathered&&st.selected_d2h==probe.gather_bytes,"H2 witness counts");
    report={probe.groups,probe.candidates,probe.gathered,probe.committed,probe.gather_bytes,
        probe.pressure,probe.bad_select,probe.live_close,st.frame_h2d,st.summary_d2h,st.h2d,st.d2h,
        st.device_bytes,st.pinned_bytes,st.scratch_bound,st.peak_reserved,st.context_destroyed};
    return result;
}

}
