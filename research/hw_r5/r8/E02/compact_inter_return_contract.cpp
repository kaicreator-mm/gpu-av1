// Exact compact P-return research contract; no production wire change.
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstdlib>
#include <dlfcn.h>
#include <fstream>
#include <iostream>
#include <map>
#include <numeric>
#include <span>
#include <stdexcept>
#include <vector>
#include "key_assets.inc"
namespace {
using Bytes=std::vector<uint8_t>;
void need(bool x,const char* m){if(!x)throw std::runtime_error(m);}
struct Layout {
    unsigned n;
    explicit Layout(unsigned size):n(size){need(n==16||n==32||n==64,"TX extent");}
    size_t pixels()const{return size_t(n)*n;}
    size_t full_bytes()const{return 116+4*pixels();}
    size_t compact_bytes()const{return 116+2*pixels();}
    size_t ac_offset(unsigned lane)const{need(lane<2,"AC lane");return 116+lane*pixels();}
};
struct Implicit {Bytes recon;uint64_t sse{};};
Implicit restore(std::span<const uint8_t> source,std::span<const uint8_t> reference,int delta,uint64_t expected){
    need(source.size()==reference.size()&&!source.empty()&&delta>=-256&&delta<=256,"implicit extent");
    Implicit r;r.recon.resize(source.size());
    for(size_t i=0;i<source.size();++i){
        const int v=std::clamp(int(reference[i])+delta,0,255);
        r.recon[i]=uint8_t(v);const int d=int(source[i])-v;r.sse+=d*d;
    }
    need(r.sse==expected,"implicit SSE identity");return r;
}
using Anchor=int(*)(int,const unsigned char*,const unsigned char*,const int*,int,const int*,const int64_t*,int*,int64_t*,unsigned char*,int*);
Bytes load(std::ifstream& in,unsigned frame){constexpr size_t extent=1920*1080*3/2;Bytes b(extent);in.seekg(uint64_t(frame)*extent);in.read(reinterpret_cast<char*>(b.data()),b.size());need(size_t(in.gcount())==extent,"frame extent");return b;}
Bytes block(const Bytes& b,unsigned p,unsigned x,unsigned y,unsigned n){
    const unsigned w=p?960:1920,h=p?540:1080;
    const size_t base=p?1920*1080+(p-1)*960*540:0;
    Bytes r(n*n);for(unsigned j=0;j<n;++j)for(unsigned i=0;i<n;++i)r[j*n+i]=b.at(base+std::min(y+j,h-1)*w+std::min(x+i,w-1));return r;
}
}
int main(int argc,char** argv){
 try{
    need(argc==4,"algorithm source recon");
    void* lib=dlopen(argv[1],RTLD_NOW|RTLD_LOCAL);need(lib,"algorithm");auto anchor=reinterpret_cast<Anchor>(dlsym(lib,"inter_anchor"));need(anchor,"anchor");
    std::ifstream src(argv[2],std::ios::binary),rec(argv[3],std::ios::binary);need(bool(src)&&bool(rec),"inputs");
    uint64_t regions=0,nonzero=0,full=0,compact=0,pixels=0;
    for(unsigned n:{16u,32u,64u}){
        const int* levels=n==16?levels16:n==32?levels32:levels64;
        const int* basis=n==16?basis16:n==32?basis32:basis64;
        const int64_t* norm=n==16?norm16:n==32?norm32:norm64;
        std::map<int,int> best;
        for(int q=-1023;q<=1023;++q){auto v=levels[q+1023];auto j=best.find(v);if(j==best.end()||std::pair(std::abs(q),q)<std::pair(std::abs(j->second),j->second))best[v]=q;}
        std::vector<std::pair<int,int>> table(best.begin(),best.end());
        Layout layout(n);need(layout.ac_offset(1)+layout.pixels()==layout.compact_bytes(),"AC wire extent");
        for(unsigned frame=1;frame<120;frame+=10){
            if(frame%40==0)continue;
            auto s=load(src,frame),r=load(rec,frame-1);
            for(unsigned plane=0;plane<3;++plane){
                const unsigned w=plane?960:1920,h=plane?540:1080;
                for(unsigned k=0;k<9;++k){
                    const unsigned x=(k%3)*(w-n)/2,y=(k/3)*(h-n)/2;
                    auto a=block(s,plane,x,y,n),b=block(r,plane,x,y,n);
                    const double mean=double(std::accumulate(a.begin(),a.end(),0)-std::accumulate(b.begin(),b.end(),0))/a.size();
                    auto j=std::lower_bound(table.begin(),table.end(),mean,[](auto v,double m){return v.first<m;})-table.begin();
                    std::vector<std::pair<int,int>> pairs{table.begin()+std::max<ptrdiff_t>(0,j-2),table.begin()+std::min<ptrdiff_t>(table.size(),j+3)};
                    pairs.push_back({0,0});std::sort(pairs.begin(),pairs.end());pairs.erase(std::unique(pairs.begin(),pairs.end()),pairs.end());
                    std::array<int,12> flat{};need(pairs.size()<=6,"anchor pairs");for(size_t i=0;i<pairs.size();++i){flat[2*i]=pairs[i].first;flat[2*i+1]=pairs[i].second;}
                    Bytes actual(n*n);std::array<int,15> ac{};int selected=-1;int64_t err=-1;
                    need(anchor(n,a.data(),b.data(),flat.data(),pairs.size(),basis,norm,&selected,&err,actual.data(),ac.data())==0&&selected>=0&&size_t(selected)<pairs.size()&&err>=0,"actual anchor");
                    auto [delta,q]=pairs[selected];need(levels[q+1023]==delta,"native level identity");
                    auto restored=restore(a,b,delta,uint64_t(err));need(restored.recon==actual,"anchor exact bytes");
                    uint64_t zero_sse=0;for(size_t i=0;i<a.size();++i){int v=int(a[i])-b[i];zero_sse+=v*v;}
                    need(restore(a,b,0,zero_sse).recon==b,"zero exact bytes");
                    bool rejected=false;try{restore(a,b,delta,uint64_t(err)+1);}catch(const std::runtime_error&){rejected=true;}need(rejected,"bad SSE refusal");
                    ++regions;nonzero+=q!=0;full+=layout.full_bytes();compact+=layout.compact_bytes();pixels+=layout.pixels();
                }
            }
        }
    }
    dlclose(lib);need(regions>0&&nonzero>0&&full-compact==2*pixels,"coverage");
    std::cout<<"PASS sampled_real_regions="<<regions<<" nonzero_anchor="<<nonzero<<" full_record_bytes="<<full<<" compact_record_bytes="<<compact<<" saved_bytes="<<full-compact<<" exact_anchor_zero=1 bad_sse_refused=1 physical_transfer_changed=0\n";
 }catch(const std::exception& e){std::cerr<<e.what()<<'\n';return 1;}
}
