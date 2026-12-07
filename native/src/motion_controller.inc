// Bounded full-SB64 integer motion strategy. Reuse H01 top2 comparator
// and H03 mv_contract static symbol tables, not the dirty N03 worktree.
// Motion vectors here are even integer luma pixels; wire differences
// are eighth-luma units. Single LAST, no fractional/compound/NEAR.
struct Motion {int dy{},dx{};auto operator<=>(const Motion&)const=default;};
struct MotionState {
    int cols,rows;std::vector<Motion> committed;
    MotionState(int c,int r):cols(c),rows(r){committed.reserve(c*r);}
};
struct MotionSearch {Motion best{};uint64_t zero{},error{},count{};bool valid{};};
MotionSearch search_motion(const Frame& f,const gav1_frame_view& ref,int bx,int by){
    MotionSearch result;
    auto best=std::tuple(UINT64_MAX,0,0,0);
    for(int dy=-16;dy<=16;dy+=2)for(int dx=-16;dx<=16;dx+=2){
        if(bx*64+dx<0||by*64+dy<0||bx*64+dx+64>f.w||by*64+dy+64>f.h)continue;
        uint64_t sse=0;
        for(int p=0;p<3;p++){
            int scale=p?2:1,n=64/scale;
            for(int j=0;j<n;j++){
                auto a=f.src.plane[p]+(by*n+j)*f.src.stride[p]+bx*n;
                auto b=ref.plane[p]+(by*n+j+dy/scale)*ref.stride[p]+bx*n+dx/scale;
                for(int i=0;i<n;i++){int d=int(a[i])-int(b[i]);sse+=d*d;}
            }
        }
        ++result.count;
        if(!dx&&!dy){result.zero=sse;continue;}
        auto key=std::tuple(sse,std::abs(dx)+std::abs(dy),dy,dx);
        if(key<best){best=key;result.best={dy,dx};result.error=sse;result.valid=true;}
    }
    need(result.count&&result.valid,"motion search domain");return result;
}
struct MotionInfo {Motion pred{};int num{},new_ctx{},drl{};};
MotionInfo motion_stack(const MotionState& m,int bx,int by){
    need(m.committed.size()==size_t(by*m.cols+bx),"motion causal prefix");
    struct Entry{Motion mv;int weight;bool near;};
    std::vector<Entry> stack;int num_new=0;
    auto add=[&](int x,int y,int weight,bool near){
        if(x<0||y<0||x>=m.cols||y>=m.rows)return;
        size_t id=y*m.cols+x;if(id>=m.committed.size())return;
        auto v=m.committed[id];if(near&&v!=Motion{})++num_new;
        auto it=std::find_if(stack.begin(),stack.end(),[&](auto e){return e.mv==v;});
        if(it==stack.end())stack.push_back({v,weight,near});else it->weight+=weight;
    };
    add(bx,by-1,32,true);add(bx-1,by,32,true);add(bx+1,by-1,4,true);
    for(auto& e:stack)e.weight+=640;
    add(bx-1,by-1,4,false);
    for(int j=0;j<2;j++){add(bx,by-1,32,false);add(bx-1,by,32,false);}
    std::stable_sort(stack.begin(),stack.end(),[](auto a,auto b){return std::tie(a.near,a.weight)>std::tie(b.near,b.weight);});
    need(stack.size()<=4,"motion stack bound");
    int close=int(bx>0)+int(by>0);
    MotionInfo out;out.num=stack.size();out.new_ctx=close?(close==1?3:5)-int(num_new>0):0;
    if(out.num)out.pred=stack[0].mv;
    if(out.num>1)out.drl=stack[0].weight>=640?int(stack[1].weight<640):2;
    return out;
}
void motion_component(Rows& r,int x,int y,int axis,int delta){
    static constexpr uint16_t sign[]={16384,32768},classes[]={28672,30976,31858,32320,32551,32656,32740,32757,32762,32767,32768};
    static constexpr uint16_t class0[]={216*128,32768},fr0[2][4]={{16384,24576,26624,32768},{12288,21248,24128,32768}},fr[]={8192,17408,21248,32768};
    static constexpr uint16_t bits[10]={136*128,140*128,148*128,160*128,176*128,192*128,224*128,234*128,234*128,240*128};
    int m=std::abs(delta);need(m&&m<=256&&m%16==0,"motion delta");
    int cls=0;for(int z=(m-1)>>4;z;z>>=1)++cls;
    int fraction=((m-1)>>1)&3;
    sym(r,26,x,y,axis,delta<0,sign);sym(r,27,x,y,axis,cls,classes);
    if(!cls){int d=(m-1)>>3;sym(r,28,x,y,axis,d,class0);sym(r,29,x,y,axis*2+d,fraction,fr0[d]);}
    else{
        int d=(m-(2<<(cls+2))-1)>>3;need(d>=0&&d<(1<<cls),"motion class offset");
        for(int i=0;i<cls;i++){uint16_t cdf[]={bits[i],32768};sym(r,30,x,y,axis*10+i,(d>>i)&1,cdf);}
        sym(r,31,x,y,axis,fraction,fr);
    }
}
Rows motion_symbols(const MotionInfo& info,Motion v,int x,int y){
    static constexpr uint16_t newmv[6][2]={{24035,32768},{16630,32768},{15339,32768},{8386,32768},{12222,32768},{4676,32768}};
    static constexpr uint16_t zero[]={2175,32768},drl[3][2]={{13104,32768},{24560,32768},{18945,32768}},joint[]={4096,11264,19328,32768};
    Rows r;sym(r,21,x,y,info.new_ctx,v==Motion{},newmv[info.new_ctx]);
    if(v==Motion{}){sym(r,22,x,y,0,0,zero);return r;}
    if(info.num>1)sym(r,24,x,y,info.drl,0,drl[info.drl]);
    int dy=8*(v.dy-info.pred.dy),dx=8*(v.dx-info.pred.dx);
    sym(r,25,x,y,0,2*int(dy!=0)+int(dx!=0),joint);
    if(dy)motion_component(r,x,y,0,dy);
    if(dx)motion_component(r,x,y,1,dx);
    return r;
}
void consume_motion_sb(Frame& f,const gav1_frame_view& ref,MotionState& state,int bx,int by){
    auto search=search_motion(f,ref,bx,by);auto info=motion_stack(state,bx,by);
    std::array<Motion,2> candidates{Motion{},search.best};
    std::array<PreparedSB,2> data;
    std::array<Rows,2> modes;
    std::array<std::unique_ptr<InterTrial>,2> trials;
    std::array<std::tuple<double,double,uint64_t,Motion>,2> keys;
    for(size_t i=0;i<candidates.size();i++){
        auto v=candidates[i];auto& d=data[i];d.dx=v.dx;d.dy=v.dy;
        precompute(d,f,ref,bx,by,true);
        modes[i]=motion_symbols(info,v,2*bx,2*by);
        trials[i]=std::make_unique<InterTrial>(f,bx,by,ref,d,&modes[i]);
        auto& t=*trials[i];t.part(2*bx,2*by,64,0);t.inter_leaf(2*bx,2*by,64);
        double bits=rate(t.rows);keys[i]={t.sse+lambda_rd*bits,bits,t.sse,v};
        need(d.consumed.size()==d.cache.size(),"motion mandatory consumption");
        f.result.prepared+=d.precomputed;f.result.conditional+=d.late;f.result.reused+=d.hits;
        f.result.peak_payload=std::max(f.result.peak_payload,d.bytes);
    }
    size_t chosen=keys[1]<keys[0]?1:0;
    auto& t=*trials[chosen];t.commit();state.committed.push_back(candidates[chosen]);
    ++f.result.sb;f.result.motion_selected+=chosen;f.result.motion_tested+=search.count;
    if(f.diagnostic){
        // Fixed little-endian 14 signed/unsigned 64-bit fields per SB.
        // Includes exact search top2, predictor, context, and actual
        // selected vector. Can be replayed by independent H01/H03 code.
        auto& b=f.result.motion;
        for(int64_t v:{int64_t(bx),int64_t(by),int64_t(search.zero),int64_t(search.best.dx),int64_t(search.best.dy),
            int64_t(search.error),int64_t(search.count),int64_t(info.pred.dx),int64_t(info.pred.dy),int64_t(info.num),
            int64_t(info.new_ctx),int64_t(info.drl),int64_t(candidates[chosen].dx),int64_t(candidates[chosen].dy)})put(b,v,8);
        auto& r=f.result.canonical;put(r,bx,2);put(r,by,2);put(r,chosen,1);
        for(auto& k:keys){f64(r,std::get<0>(k));f64(r,std::get<1>(k));put(r,std::get<2>(k),8);}
        put(r,t.decisions.size(),4);cat(r,t.decisions);
    }
}
