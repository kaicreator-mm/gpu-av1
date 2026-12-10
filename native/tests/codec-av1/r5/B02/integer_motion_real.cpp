#include "integer_search.hpp"
#include <chrono>
#include <fstream>
#include <iostream>
#include <random>
#include <tuple>
using namespace gav1::r5::motion;
using namespace hetero;
unsigned checks=0;
void need(bool x,const char* msg){++checks;if(!x)throw std::runtime_error(msg);}
template<class F>void reject(F f){bool caught=false;try{f();}catch(const std::exception&){caught=true;}need(caught,"expected reject");}
constexpr int W=640,H=384,B=16,N=W*H/B/B;
std::vector<uint8_t> pyramid(const std::vector<uint8_t>& a){
    std::vector<uint8_t> p(W*H/4);
    for(int y=0;y<H/2;++y)for(int x=0;x<W/2;++x){size_t i=2*y*W+2*x;p[y*W/2+x]=(unsigned(a[i])+a[i+1]+a[i+W]+a[i+W+1]+2)/4;}
    return p;
}
Candidate cost(const std::vector<uint8_t>& a,const std::vector<uint8_t>& b,int w,int h,int size,int x,int y,int dx,int dy){
    if(x+dx<0||y+dy<0||x+dx+size>w||y+dy+size>h)return {invalid,dx,dy};
    uint32_t z=0;
    for(int j=0;j<size;++j){auto* l=a.data()+(y+j)*w+x;auto* r=b.data()+(y+dy+j)*w+x+dx;for(int i=0;i<size;++i)z+=std::abs(int(l[i])-int(r[i]));}
    return {z,dx,dy};
}
bool less(Candidate a,Candidate b){return std::tie(a.sad,a.dy,a.dx)<std::tie(b.sad,b.dy,b.dx);}
std::vector<Top> oracle(const std::vector<uint8_t>& a,const std::vector<uint8_t>& b){
    auto p=pyramid(a),q=pyramid(b);std::vector<Top> out(N);
    for(int k=0;k<N;++k){
        int x=k%(W/B)*B,y=k/(W/B)*B;Candidate best{invalid,0,0};
        for(int dy=-8;dy<=8;++dy)for(int dx=-8;dx<=8;++dx){auto c=cost(p,q,W/2,H/2,8,x/2,y/2,dx,dy);if(c.sad!=invalid&&less(c,best))best=c;}
        std::vector<Candidate> cs;cs.reserve(26);
        auto add=[&](int dx,int dy){if(std::abs(dx)>16||std::abs(dy)>16)return;auto c=cost(a,b,W,H,16,x,y,dx,dy);if(c.sad!=invalid&&std::find(cs.begin(),cs.end(),c)==cs.end())cs.push_back(c);};
        for(int dy=-2;dy<=2;++dy)for(int dx=-2;dx<=2;++dx)add(2*best.dx+dx,2*best.dy+dy);
        add(0,0);std::sort(cs.begin(),cs.end(),less);out[k].fill({invalid,0,0});std::copy_n(cs.begin(),std::min<size_t>(4,cs.size()),out[k].begin());out[k][4]=cost(a,b,W,H,16,x,y,0,0);
    }return out;
}
// Independent direct Hadamard matrix oracle (not GPU butterfly ordering).
HalfCandidate halfcost(const std::vector<uint8_t>& a,const std::vector<uint8_t>& b,int x,int y,int dx,int dy){
    auto floor2=[](int z){return z>=0?z/2:-((-z+1)/2);};
    int ix=floor2(dx),iy=floor2(dy),fx=dx-2*ix,fy=dy-2*iy;
    if(std::abs(dx)>32||std::abs(dy)>32||x+ix<0||y+iy<0||x+ix+16+fx>W||y+iy+16+fy>H)return {invalid,invalid,dx,dy};
    uint32_t sad=0,satd=0;
    constexpr int m[4][4]={{1,1,1,1},{1,1,-1,-1},{1,-1,-1,1},{1,-1,1,-1}};
    for(int ty=0;ty<16;ty+=4)for(int tx=0;tx<16;tx+=4){
        int d[4][4]{};
        for(int j=0;j<4;++j)for(int i=0;i<4;++i){
            int u=x+tx+i,v=y+ty+j,k=(v+iy)*W+u+ix;
            int pred=((2-fx)*(2-fy)*b[k]+fx*(2-fy)*b[k+fx]+(2-fx)*fy*b[k+fy*W]+fx*fy*b[k+fy*W+fx]+2)/4;
            d[j][i]=int(a[v*W+u])-pred;sad+=std::abs(d[j][i]);
        }
        unsigned z=0;
        for(int j=0;j<4;++j)for(int i=0;i<4;++i){
            int c=0;for(int v=0;v<4;++v)for(int u=0;u<4;++u)c+=m[j][v]*d[v][u]*m[i][u];z+=std::abs(c);
        }satd+=(z+1)/2;
    }return {sad,satd,dx,dy};
}
std::vector<HalfTop> half_oracle(const std::vector<uint8_t>& a,const std::vector<uint8_t>& b,const std::vector<Top>& ints){
    std::vector<HalfTop> out(N);
    for(int k=0;k<N;++k){
        int x=k%(W/B)*B,y=k/(W/B)*B;std::vector<HalfCandidate> c;
        auto add=[&](int dx,int dy){auto v=halfcost(a,b,x,y,dx,dy);if(v.satd!=invalid&&std::find(c.begin(),c.end(),v)==c.end())c.push_back(v);};
        for(unsigned seed=0;seed<4;++seed)if(ints[k][seed].sad!=invalid)
            for(int dy=-1;dy<=1;++dy)for(int dx=-1;dx<=1;++dx)add(2*ints[k][seed].dx+dx,2*ints[k][seed].dy+dy);
        add(0,0);std::sort(c.begin(),c.end(),[](auto a,auto b){return std::tie(a.satd,a.sad,a.dy2,a.dx2)<std::tie(b.satd,b.sad,b.dy2,b.dx2);});
        out[k].fill({invalid,invalid,0,0});std::copy_n(c.begin(),std::min<size_t>(4,c.size()),out[k].begin());out[k][4]=halfcost(a,b,x,y,0,0);
    }return out;
}
CompletionProof wait(CompletionEvent& e){auto end=std::chrono::steady_clock::now()+std::chrono::seconds(20);while(std::chrono::steady_clock::now()<end){if(auto p=e.proof())return *p;if(e.poll()==EventStatus::failed)throw std::runtime_error("motion failed");std::this_thread::yield();}throw std::runtime_error("motion timeout");}
int main(int argc,char** argv){try{
    ResourceProfile p{};p.snapshot=1;p.gpu_admitted=true;p.admitted[Resource::device_bytes]=64*1024*1024;p.admitted[Resource::pinned_bytes]=p.admitted[Resource::host_bytes]=8*1024*1024;p.admitted[Resource::task_slots]=p.admitted[Resource::event_slots]=1;
    auto bad=p;bad.admitted[Resource::device_bytes]=1;reject([&]{IntegerSearch s(bad,W,H);});
    IntegerSearch gpu(p,W,H,true);auto caps=p.admitted;caps[Resource::device_bytes]-=gpu.device_bytes();caps[Resource::host_bytes]-=gpu.pinned_bytes();caps[Resource::pinned_bytes]-=gpu.pinned_bytes();CreditLedger ledger(caps);
    Credits work{};work[Resource::task_slots]=work[Resource::event_slots]=1;
    std::vector<uint8_t> a(W*H),b(W*H);std::vector<Top> out(N);std::vector<HalfTop> half(N);std::mt19937 rng(7131);for(auto& x:b)x=uint8_t(rng()%256);
    unsigned id=0;
    auto run=[&](const char* name,int dx,int dy){
        auto ref=oracle(a,b);auto href=half_oracle(a,b,ref);auto op=ledger.operation(++id);auto t=ledger.admit(work,op);need(bool(t),"work admission");
        reject([&]{gpu.submit(op,std::span(a).first(10),b,out);});
        auto e=gpu.submit(op,a,b,out,half);auto proof=wait(*e);ledger.complete(*t,proof);
        need(out==ref,"GPU CPU exact top-K");need(half==href,"GPU CPU exact half/SATD");
        unsigned known=0,zero=0,half_known=0,half_zero=0;
        for(int k=0;k<N;++k){auto z=out[k][0];need(z.sad!=invalid,"valid winner");need(out[k][4].dx==0&&out[k][4].dy==0&&out[k][4].sad!=invalid,"explicit zero retained");if(z.dx==dx&&z.dy==dy&&z.sad==0)++known;if(z.sad==0)++zero;auto hv=half[k][0];need(hv.satd!=invalid&&half[k][4].dx2==0&&half[k][4].dy2==0,"half winner and zero");if(hv.sad==0)++half_zero;if(hv.dx2==(std::string_view(name)=="translation"?2*dx:dx)&&hv.dy2==(std::string_view(name)=="translation"?2*dy:dy)&&hv.satd==0)++half_known;}
        if(std::string_view(name)=="translation")need(known>=((W/B)-2)*((H/B)-2),"known interior translation");
        if(std::string_view(name)=="cut")need(zero==0&&half_zero==0,"scene cut not false exact");
        if(std::string_view(name)=="half-translation")std::cerr<<"HALF_PERIODIC_DIAGNOSTIC known="<<half_known<<" required="<<((W/B)-4)*((H/B)-4)<<"\n";
        if(std::string_view(name)=="half-translation-nonperiodic")need(half_known>=((W/B)-4)*((H/B)-4),"half translation interior");
        std::cout<<"MOTION "<<name<<" blocks="<<N<<" exact_top4=1 explicit_zero=1 known="<<known<<" zero_sad="<<zero<<" half_exact=1 half_known="<<half_known<<" half_zero="<<half_zero<<"\n";
    };
    for(int y=0;y<H;++y)for(int x=0;x<W;++x)a[y*W+x]=b[std::clamp(y-6,0,H-1)*W+std::clamp(x+8,0,W-1)];
    run("translation",8,-6);
    // Smooth texture ensures the integer coarse seed remains near half shift.
    for(int y=0;y<H;++y)for(int x=0;x<W;++x)b[y*W+x]=uint8_t((x*3+y*5+(x*y)%37)%251);
    for(int y=0;y<H;++y)for(int x=0;x<W;++x){int u=std::clamp(x+4,0,W-1),v=std::clamp(y-3,0,H-1);a[y*W+x]=(unsigned(b[v*W+u])+b[v*W+std::min(u+1,W-1)]+1)/2;}
    run("half-translation",9,-6);
    // Fixed nonperiodic, low-pass random texture: avoids periodic aliasing.
    std::vector<uint8_t> noise(W*H);for(auto& q:noise)q=uint8_t(rng()%256);
    for(int y=0;y<H;++y)for(int x=0;x<W;++x){unsigned z=0;for(int j=-2;j<=2;++j)for(int i=-2;i<=2;++i)z+=noise[std::clamp(y+j,0,H-1)*W+std::clamp(x+i,0,W-1)];b[y*W+x]=uint8_t((z+12)/25);}
    for(int y=0;y<H;++y)for(int x=0;x<W;++x){int u=std::clamp(x+4,0,W-1),v=std::clamp(y-3,0,H-1);a[y*W+x]=(unsigned(b[v*W+u])+b[v*W+std::min(u+1,W-1)]+1)/2;}
    run("half-translation-nonperiodic",9,-6);
    for(auto& x:b)x=uint8_t(rng()%256);
    for(auto& x:a)x=uint8_t(rng()%256);
    run("cut",0,0);
    std::fill(a.begin(),a.end(),77);std::fill(b.begin(),b.end(),77);run("tie",0,0);
    if(argc==2){std::ifstream f(argv[1],std::ios::binary);need(bool(f),"raw source");f.read(reinterpret_cast<char*>(b.data()),b.size());need(f.gcount()==std::streamsize(b.size()),"raw first");f.read(reinterpret_cast<char*>(a.data()),a.size());need(f.gcount()==std::streamsize(a.size()),"raw second");run("historical-real",0,0);}
    else need(argc==1,"usage");
    need(!ledger.live()&&ledger.used()==Credits{}&&gpu.close(),"terminal");
    std::cout<<"B02_HALF checks="<<checks<<" device="<<gpu.device_bytes()<<" pinned="<<gpu.pinned_bytes()<<" PASS\n";
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}return 0;}
