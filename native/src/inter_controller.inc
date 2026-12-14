// Fixed GLOBALMV P-frame intermediate vertical slice. Included in the
// controller translation unit to share native numerics, context and entropy.
// Numeric keys are scoped to one SB and one root trial; no cross-frame cache.
using XY=std::pair<int,int>;
using Grid=std::map<XY,SmallCell>;
using WorkKey=std::tuple<int,int,int,int,int,int,int>; // root x/y/size, plane, physical x/y, TX
using RegionKey=std::tuple<int,int,int,int>; // plane, x, y, transform size
RegionKey physical_region(const WorkKey& k){auto [rx,ry,root,p,x,y,n]=k;(void)rx;(void)ry;(void)root;return {p,x,y,n};}
struct PreparedSB {
    std::map<WorkKey,Numeric> cache;
    std::map<WorkKey,bool> consumed;
    // Only populated by the GPU-native mandatory-region producer. The
    // source and reference are immutable for this P frame.
    std::map<RegionKey,WorkKey> region_index;
    uint64_t precomputed{},late{},hits{},conditional_reused{};
    size_t bytes{};
};
Bytes ref_crop(const gav1_frame_view& v,int p,int x,int y,int n){
    Bytes b;b.reserve(n*n);for(int j=0;j<n;j++){auto z=v.plane[p]+(y+j)*v.stride[p]+x;b.insert(b.end(),z,z+n);}return b;
}
WorkKey work_key(int x,int y,int root,int p,int a,int b,int n){return {x,y,root,p,a,b,n};}
Numeric compute_key(const Frame& f,const gav1_frame_view& ref,const WorkKey& key){
    auto [x,y,root,p,a,b,n]=key;(void)x;(void)y;(void)root;
    return numeric(f.alg,f.crop(p,a,b,n),ref_crop(ref,p,a,b,n),n,-1);
}
size_t numeric_bytes(const Numeric& n){
    size_t b=sizeof(Numeric)+n.choices.capacity()*sizeof(NumericChoice)+n.proposals.capacity()*sizeof(decltype(n.proposals)::value_type);
    for(auto& c:n.choices)b+=c.recon.capacity();
    return b;
}
using NumericDrafts=std::vector<std::pair<WorkKey,NumericDraft>>;
void publish_numeric_value(PreparedSB& data,const WorkKey& k,Numeric v){
    data.bytes+=numeric_bytes(v);need(data.cache.emplace(k,std::move(v)).second,"duplicate mandatory numeric");++data.precomputed;
}
std::vector<WorkKey> mandatory_keys(const Frame& f,int bx,int by){
    std::vector<WorkKey> keys;
    auto leaf=[&](int x,int y,int root){
        for(int p=0;p<3;p++)keys.push_back(work_key(x,y,root,p,x*(p?16:32),y*(p?16:32),p?root/2:root));
        for(int j=0;j<2;j++)for(int i=0;i<2;i++)keys.push_back(work_key(x,y,root,0,x*32+i*root/2,y*32+j*root/2,root/2));
    };
    leaf(2*bx,2*by,64);
    if((by+1)*64<=f.vh)for(int j=0;j<2;j++)for(int i=0;i<2;i++)leaf(2*bx+i,2*by+j,32);
    need(keys.size()<=35,"mandatory key bound");return keys;
}
void collect_numeric(PreparedSB& data,const Frame& f,const gav1_frame_view& ref,int bx,int by,bool defer,NumericDrafts& drafts,std::vector<int>& input,std::vector<InverseRegion>& regions){
    const auto initial=input.size();
    for(auto k:mandatory_keys(f,bx,by)){
        if(!defer){publish_numeric_value(data,k,compute_key(f,ref,k));continue;}
        auto [rx,ry,root,p,a,b,n]=k;(void)rx;(void)ry;(void)root;
        drafts.emplace_back(k,prepare_numeric(f.alg,f.crop(p,a,b,n),ref_crop(ref,p,a,b,n),n,-1,input));
        for(size_t j=0;j<drafts.back().second.pending.size();++j)regions.push_back({unsigned(p),unsigned(a),unsigned(b),unsigned(n)});
    }
    need(drafts.size()<=35&&input.size()-initial<=inverse_batch_limit*inverse_input_ints,"SB draft bound");
}
void finish_precompute(PreparedSB& data,NumericDrafts& drafts,std::span<const int> output,InverseResultMode mode){
    for(auto& [key,draft]:drafts)publish_numeric_value(data,key,finish_numeric(std::move(draft),output,mode));
    need(data.precomputed<=35&&data.bytes<=512*1024,"mandatory SB payload bound");
}
void precompute(PreparedSB& data,const Frame& f,const gav1_frame_view& ref,int bx,int by,const InverseBatchExecutor* inverse_batch=nullptr,InverseResultMode result_mode=InverseResultMode::full){
    NumericDrafts drafts;
    std::vector<int> input;
    std::vector<InverseRegion> regions;
    collect_numeric(data,f,ref,bx,by,bool(inverse_batch),drafts,input,regions);
    const auto count=input.size()/inverse_input_ints;
    need(input.size()%inverse_input_ints==0&&count<=inverse_batch_limit,"inverse batch extent");
    std::vector<int> output(count*inverse_result_ints(result_mode));
    need(regions.size()==count,"inverse region count");
    if(count)(*inverse_batch)(input,output,unsigned(count),regions);
    finish_precompute(data,drafts,output,result_mode);
}
struct InterTrial:Trial {
    const gav1_frame_view& ref;PreparedSB& data;KeyOutput& staged;
    InterTrial(Frame& f,int bx,int by,const gav1_frame_view& r,PreparedSB& d,KeyOutput& diagnostics):Trial(f,bx,by),ref(r),data(d),staged(diagnostics){}
    SmallCell neighbor(const Grid& g,int x,int y)const{
        auto i=g.find({x,y});if(i!=g.end())return i->second;
        if(x<0||y<0)return {};
        auto c=cell(x/2,y/2);return c.size?c.grid[(y%2)*2+x%2]:SmallCell{};
    }
    void mark(Grid& g,int x,int y,int n,Ctx c={}){for(int j=0;j<n/16;j++)for(int i=0;i<n/16;i++)g[{x+i,y+j}]={n,c};}
    const gav1_rate_profile* luma_profile(const Grid& g,int x,int y,int n,int root){
        std::array<Ctx,4>a{},l{};uint8_t weights[8]{};int k=n/16;
        for(int i=0;i<k;i++){a[i]=neighbor(g,x+i,y-1).c;l[i]=neighbor(g,x-1,y+i).c;weights[i]=4;weights[k+i]=std::min(16,f.vh-(y+i)*16)/4;}
        const gav1_rate_profile* p=nullptr;need(gav1_inter_profile(n,0,n!=root,a.data(),l.data(),k,weights,&p)==GAV1_OK,"inter luma profile");return p;
    }
    std::vector<Candidate> get_numeric(int x,int y,int root,int p,int a,int b,int n,int sx,int sy,const gav1_rate_profile* profile){
        auto key=work_key(x,y,root,p,a,b,n);auto i=data.cache.find(key);
        if(i==data.cache.end()){
            auto cached=data.region_index.find(physical_region(key));
            auto v=cached==data.region_index.end()?compute_key(f,ref,key):data.cache.at(cached->second);
            if(cached!=data.region_index.end())++data.conditional_reused;
            data.bytes+=numeric_bytes(v);
            i=data.cache.emplace(key,std::move(v)).first;++data.late;
            need(data.cache.size()<=55&&data.bytes<=512*1024,"conditional payload bound");
        }
        auto& z=i->second;
        if(data.consumed.emplace(key,true).second){
            staged.candidates+=z.proposals.size();staged.ac+=z.ac;
            if(f.diagnostic)for(auto& [role,v]:z.proposals){auto& out=staged.proposals;for(int k:{sx,sy,n,p,role})put(out,k,4);for(int q:v)put(out,q,2);}
        }else ++data.hits;
        return bind_numeric(z,n,p,sx,sy,profile);
    }
    Rows tree_symbols(int x,int y,int root,int mask,bool split,std::vector<std::tuple<int,int,int>>& leaves){
        Rows r;Grid g;
        auto walk=[&](auto&& self,int a,int b,int n,int depth,int q)->void{
            bool child=depth==0?split:depth==1&&root==64&&(mask&(1<<q));
            if(depth<2){
                int ctx=(root==64?0:6)+3*int(n!=root)+int(neighbor(g,a,b-1).n<n)+int(neighbor(g,a-1,b).n<n);
                switch(ctx){
#define S(C) case C:sym(r,23,a,b,ctx,child,txsplit##C);break;
                    S(0)S(1)S(2)S(3)S(4)S(5)S(6)S(7)S(8)S(9)S(10)S(11)S(12)S(13)S(14)S(15)S(16)S(17)S(18)S(19)S(20)
#undef S
                    default:throw std::runtime_error("TX split context");
                }
            }
            if(child){need(n>16&&depth<2,"TX depth");for(int j=0;j<2;j++)for(int i=0;i<2;i++)self(self,a+i*n/32,b+j*n/32,n/2,depth+1,j*2+i);}
            else{mark(g,a,b,n);leaves.emplace_back(a,b,n);}
        };
        walk(walk,x,y,root,0,0);return r;
    }
    Candidate tree_candidate(int x,int y,int root,int mask,std::vector<uint64_t>* coarse_errors=nullptr){
        Candidate r;r.split=true;r.recon.resize(root*root);std::vector<std::tuple<int,int,int>> leaves;
        r.tree_rows=tree_symbols(x*2,y*2,root,mask,true,leaves);Sum bits;
        for(auto [a,b,n]:leaves){
            auto cs=get_numeric(x,y,root,0,a*16,b*16,n,a,b,luma_profile(r.tree_grid,a,b,n,root));
            auto it=std::min_element(cs.begin(),cs.end(),[](auto& a,auto& b){return score(a)<score(b);});auto& c=*it;
            if(coarse_errors)coarse_errors->push_back(c.sse);
            mark(r.tree_grid,a,b,n,c.ctx);r.nonzero|=c.nonzero;r.sse+=c.sse;r.sse_dc+=c.sse_dc;bits.add(c.bits);
            append(r.rows,c.rows);r.key.insert(r.key.end(),c.key.begin(),c.key.end());
            for(int j=0;j<n;j++)std::copy_n(c.recon.begin()+j*n,n,r.recon.begin()+((b-y*2)*16+j)*root+(a-x*2)*16);
        }
        r.bits=bits.value();return r;
    }
    Rows inter_modes(int x,int y,int sc,bool skip,const Rows& tx){
        Rows r;if(sc==0)sym(r,13,x,y,sc,skip,skip0);else if(sc==1)sym(r,13,x,y,sc,skip,skip1);else sym(r,13,x,y,sc,skip,skip2);
        static constexpr uint16_t is_inter[]={806,32768},zero_mv[]={2175,32768};
        static constexpr uint16_t single[2][3][2]={{{16973,32768},{19647,32768},{24773,32768}},{{29744,32768},{31194,32768},{31895,32768}}};
        static constexpr uint16_t newmv[3][2]={{24035,32768},{8386,32768},{4676,32768}};
        int k=int(x>0)+int(y>0);sym(r,17,x,y,0,1,is_inter);
        for(int i=0;i<3;i++)sym(r,18+i,x,y,k?2:1,0,single[k?1:0][i]);
        sym(r,21,x,y,k==0?0:k==1?3:5,1,newmv[k]);sym(r,22,x,y,0,0,zero_mv);
        if(!skip)append(r,tx);
        return r;
    }
    void inter_leaf(int x,int y,int n){
        int k=n/32,sc=cell(x,y-1).skip+cell(x-1,y).skip;
        std::array<std::vector<Candidate>,3> cs;
        for(int p=0;p<3;p++){
            int s=p?n/2:n;cs[p]=get_numeric(x,y,n,p,x*(p?16:32),y*(p?16:32),s,x,y,p?profile(p,x,y,n):luma_profile({},2*x,2*y,n,n));
            if(!p){
                std::vector<uint64_t> e;cs[0].push_back(tree_candidate(x,y,n,0,&e));
                if(n==64){
                    need(e.size()==4,"coarse children");int hot=std::count_if(e.begin(),e.end(),[](auto z){return z>=65536;});
                    if(hot){int mask=hot>=3?15:1<<int(std::max_element(e.begin(),e.end())-e.begin());cs[0].push_back(tree_candidate(x,y,n,mask));}
                }
            }
        }
        std::vector<std::tuple<int,int,int>> dummy;Rows root=tree_symbols(2*x,2*y,n,0,false,dummy);
        auto normal=inter_modes(x,y,sc,false,root),skipped=inter_modes(x,y,sc,true,{});
        double nr=rate(normal),sr=rate(skipped),rr=rate(root);
        std::array<size_t,3> best{};bool found=false;
        std::tuple<double,double,uint64_t,std::array<std::vector<int>,3>> bestscore;
        for(size_t a=0;a<cs[0].size();a++)for(size_t b=0;b<cs[1].size();b++)for(size_t c=0;c<cs[2].size();c++){
            auto& u=cs[0][a];auto& v=cs[1][b];auto& z=cs[2][c];bool skip=!(u.nonzero||v.nonzero||z.nonzero);
            Sum sum;sum.add(u.bits);sum.add(v.bits);sum.add(z.bits);double bits=skip?sr:nr+sum.value();if(!skip&&u.split)bits+=rate(u.tree_rows)-rr;
            auto s=u.sse+v.sse+z.sse;auto key=std::tuple(s+active_lambda()*bits,bits,s,std::array{u.key,v.key,z.key});
            if(!found||key<bestscore){found=true;bestscore=std::move(key);best={a,b,c};}
        }
        need(found,"inter selection");bool skip=true;for(int p=0;p<3;p++)skip&=!cs[p][best[p]].nonzero;
        if(skip&&cs[0][best[0]].split){auto it=std::find_if(cs[0].begin(),cs[0].end(),[](auto& c){return !c.nonzero&&!c.split;});need(it!=cs[0].end(),"zero root");best[0]=it-cs[0].begin();}
        auto& y0=cs[0][best[0]];
        append(rows,skip?skipped:y0.split?inter_modes(x,y,sc,false,y0.tree_rows):normal);
        if(f.diagnostic){put(decisions,x,2);put(decisions,y,2);put(decisions,n,2);put(decisions,skip,1);}
        for(int p=0;p<3;p++){
            auto& c=cs[p][best[p]];if(!skip)append(rows,c.rows);sse+=c.sse;
            if(f.diagnostic){put(decisions,c.sse,8);put(decisions,c.sse_dc,8);put(decisions,c.split,1);put(decisions,c.dc,4);put(decisions,c.key.size(),2);for(int q:c.key)put(decisions,q,2);}
            int full=p?32:64,s=p?n/2:n,ox=(x-2*bx)*full/2,oy=(y-2*by)*full/2;
            for(int j=0;j<s;j++)std::copy_n(c.recon.begin()+j*s,s,planes[p].begin()+(oy+j)*full+ox);
        }
        for(int j=0;j<k;j++)for(int i=0;i<k;i++){
            auto& c=local[(y-2*by+j)*2+x-2*bx+i];need(!c.size,"overlap");c.size=n;c.skip=skip;
            for(int p=0;p<3;p++)c.c[p]=skip?Ctx{}:cs[p][best[p]].ctx;
            for(int v=0;v<2;v++)for(int u=0;u<2;u++)c.grid[v*2+u]=y0.split?y0.tree_grid.at({2*(x+i)+u,2*(y+j)+v}):SmallCell{n,c.c[0]};
            c.tx=c.grid[0].n;
        }
    }
};
// RD work is private until the selected trial's normative commit.
// The heap owner stays stable while InterTrial borrows its staged diagnostics.
struct SelectedInter {
    KeyOutput diagnostics;
    std::unique_ptr<InterTrial> trial;
};
std::unique_ptr<SelectedInter> select_sb(Frame& f,const gav1_frame_view& ref,PreparedSB& data,int bx,int by){
    RdScope rd(f.sb_lambda());
    auto selected=std::make_unique<SelectedInter>();
    auto no=std::make_unique<InterTrial>(f,bx,by,ref,data,selected->diagnostics);
    auto yes=std::make_unique<InterTrial>(f,bx,by,ref,data,selected->diagnostics);
    auto& none=*no;auto& split=*yes;
    int x=2*bx,y=2*by;none.part(x,y,64,0);none.inter_leaf(x,y,64);
    double b0=rate(none.rows);auto c0=std::tuple(none.sse+active_lambda()*b0,b0,none.sse,0);
    bool partial=(by+1)*64>f.vh,chosen=false;double b1=0;uint64_t s1=0;
    if(!partial){split.part(x,y,64,3);for(int j=0;j<2;j++)for(int i=0;i<2;i++){split.part(x+i,y+j,32,0);split.inter_leaf(x+i,y+j,32);}b1=rate(split.rows);s1=split.sse;chosen=std::tuple(s1+active_lambda()*b1,b1,s1,1)<c0;}
    auto& t=chosen?split:none;
    if(f.diagnostic){auto& r=selected->diagnostics.canonical;put(r,bx,2);put(r,by,2);put(r,partial?1:2,1);put(r,chosen,1);f64(r,std::get<0>(c0));f64(r,b0);put(r,none.sse,8);if(!partial){f64(r,s1+active_lambda()*b1);f64(r,b1);put(r,s1,8);}put(r,t.decisions.size(),4);cat(r,t.decisions);}
    need(data.consumed.size()==data.cache.size(),"unconsumed mandatory work");
    selected->trial=chosen?std::move(yes):std::move(no);
    return selected;
}
void commit_sb(Frame& f,PreparedSB& data,SelectedInter& selected){
    need(bool(selected.trial),"selected RD trial missing");
    selected.trial->commit();++f.result.sb;
    f.result.candidates+=selected.diagnostics.candidates;f.result.ac+=selected.diagnostics.ac;
    cat(f.result.proposals,selected.diagnostics.proposals);
    cat(f.result.canonical,selected.diagnostics.canonical);
    f.result.prepared+=data.precomputed;f.result.conditional+=data.late;f.result.reused+=data.hits;
    f.result.native_conditional_reused+=data.conditional_reused;
    f.result.peak_payload=std::max(f.result.peak_payload,data.bytes);
    selected.trial.reset();
}
void consume_sb(Frame& f,const gav1_frame_view& ref,PreparedSB& data,int bx,int by){
    auto selected=select_sb(f,ref,data,bx,by);commit_sb(f,data,*selected);
}
