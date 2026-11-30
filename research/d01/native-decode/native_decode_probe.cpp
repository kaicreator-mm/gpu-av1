// Open diagnostic for trusted, bounded reference IVF streams. Not a codec or Oracle.
#include <aom/aom_decoder.h>
#include <aom/aomdx.h>
#include <dav1d/dav1d.h>
#include <algorithm>
#include <array>
#include <cerrno>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <fstream>
#include <iostream>
#include <span>
#include <stdexcept>
#include <string>
#include <vector>

using Bytes = std::vector<std::uint8_t>;
constexpr std::size_t file_cap = 16U * 1024U * 1024U;
constexpr std::size_t decoded_cap = 128U * 1024U * 1024U;
void require(bool ok, const char* reason) { if (!ok) throw std::runtime_error(reason); }
std::uint64_t le(std::span<const std::uint8_t> b, std::size_t p, std::size_t n) {
    require(n <= 8 && p <= b.size() && n <= b.size() - p, "truncated integer");
    std::uint64_t v = 0;
    for (std::size_t i = 0; i < n; ++i) v |= std::uint64_t{b[p+i]} << (8*i);
    return v;
}
Bytes read_file(const char* path, std::size_t cap) {
    std::ifstream f(path, std::ios::binary | std::ios::ate);
    require(bool(f), "input open failed");
    const auto n = f.tellg();
    require(n >= 0 && static_cast<std::uint64_t>(n) <= cap, "input cap");
    Bytes b(static_cast<std::size_t>(n));
    f.seekg(0); f.read(reinterpret_cast<char*>(b.data()), static_cast<std::streamsize>(b.size()));
    require(bool(f), "input read failed"); return b;
}
struct Stream { unsigned w, h; std::vector<std::span<const std::uint8_t>> packets; };
Stream parse_ivf(std::span<const std::uint8_t> b) {
    require(b.size() >= 32 && std::memcmp(b.data(), "DKIF", 4)==0 && le(b,4,2)==0 && le(b,6,2)==32 && std::memcmp(b.data()+8,"AV01",4)==0, "IVF header");
    const auto w=static_cast<unsigned>(le(b,12,2)), h=static_cast<unsigned>(le(b,14,2));
    const auto count=le(b,24,4);
    require(w>=16 && h>=16 && w<=1920 && h<=1080 && w%2==0 && h%2==0 && count>=1 && count<=64 && le(b,16,4)>0 && le(b,20,4)>0, "IVF profile cap");
    require(count*std::uint64_t{w}*h*3/2<=decoded_cap, "decoded cap");
    Stream s{w,h,{}}; std::size_t p=32; std::uint64_t last=0;
    while (p<b.size()) {
        require(b.size()-p>=12,"IVF packet header");
        const auto n=static_cast<std::size_t>(le(b,p,4)); const auto pts=le(b,p+4,8); p+=12;
        require(n>0 && n<=b.size()-p && s.packets.size()<count,"IVF packet size/count");
        require(s.packets.empty() || pts>last,"IVF timestamp"); last=pts;
        s.packets.push_back(b.subspan(p,n)); p+=n;
    }
    require(s.packets.size()==count,"IVF count"); return s;
}
using Planes=std::array<const std::uint8_t*,3>;
using Strides=std::array<std::ptrdiff_t,3>;
using Frames=std::vector<Bytes>;
void append(Frames& frames, const Stream& s, const Planes& planes, const Strides& strides) {
    require(frames.size()<s.packets.size(),"too many decoded frames");
    Bytes out; out.reserve(static_cast<std::size_t>(s.w)*s.h*3/2);
    for (std::size_t p=0;p<3;++p) {
        const auto w= p==0?s.w:s.w/2, h=p==0?s.h:s.h/2;
        require(planes[p]!=nullptr && strides[p]>=static_cast<std::ptrdiff_t>(w),"unsupported plane/stride");
        for (unsigned y=0;y<h;++y) {
            const auto* row=planes[p]+static_cast<std::ptrdiff_t>(y)*strides[p];
            out.insert(out.end(),row,row+w);
        }
    }
    frames.push_back(std::move(out));
}
struct Aom {
    aom_codec_ctx_t ctx{};
    Aom(unsigned w,unsigned h) { aom_codec_dec_cfg_t cfg{2,w,h,1}; require(aom_codec_dec_init(&ctx,aom_codec_av1_dx(),&cfg,0)==AOM_CODEC_OK,"aom init"); }
    ~Aom(){ aom_codec_destroy(&ctx); }
    Aom(const Aom&)=delete; Aom& operator=(const Aom&)=delete;
};
Frames decode_aom(const Stream& s) {
    Aom a(s.w,s.h); Frames frames;
    auto drain=[&](){aom_codec_iter_t iter=nullptr; while(auto* pic=aom_codec_get_frame(&a.ctx,&iter)) {
        require(pic->fmt==AOM_IMG_FMT_I420 && pic->bit_depth==8 && pic->d_w==s.w && pic->d_h==s.h,"aom picture profile");
        append(frames,s,{pic->planes[0],pic->planes[1],pic->planes[2]},{pic->stride[0],pic->stride[1],pic->stride[2]});
    }};
    for(auto p:s.packets){require(aom_codec_decode(&a.ctx,p.data(),p.size(),nullptr)==AOM_CODEC_OK,"aom decode");drain();}
    require(aom_codec_decode(&a.ctx,nullptr,0,nullptr)==AOM_CODEC_OK,"aom flush");drain();
    require(frames.size()==s.packets.size(),"aom visible count");return frames;
}
struct Dav {
    Dav1dContext* ctx=nullptr;
    Dav(){Dav1dSettings s{};dav1d_default_settings(&s);s.n_threads=2;s.max_frame_delay=1;s.frame_size_limit=1920U*1080U;s.strict_std_compliance=1;require(dav1d_open(&ctx,&s)==0,"dav1d init");}
    ~Dav(){dav1d_close(&ctx);}
    Dav(const Dav&)=delete;Dav& operator=(const Dav&)=delete;
};
struct Picture { Dav1dPicture p{}; ~Picture(){dav1d_picture_unref(&p);} };
struct Data { Dav1dData d{}; ~Data(){dav1d_data_unref(&d);} };
Frames decode_dav(const Stream& s) {
    Dav d; Frames frames;
    auto drain=[&](){std::size_t n=0;while(true){Picture pic;const int rc=dav1d_get_picture(d.ctx,&pic.p);if(rc==DAV1D_ERR(EAGAIN))return n;require(rc==0,"dav1d receive");
        const auto& p=pic.p;require(p.p.layout==DAV1D_PIXEL_LAYOUT_I420 && p.p.bpc==8 && p.p.w==static_cast<int>(s.w) && p.p.h==static_cast<int>(s.h),"dav1d picture profile");
        append(frames,s,{static_cast<const std::uint8_t*>(p.data[0]),static_cast<const std::uint8_t*>(p.data[1]),static_cast<const std::uint8_t*>(p.data[2])},{p.stride[0],p.stride[1],p.stride[1]});++n;
    }};
    for(auto p:s.packets){Data data;auto* dest=dav1d_data_create(&data.d,p.size());require(dest!=nullptr,"dav1d packet allocation");std::memcpy(dest,p.data(),p.size());
        for(std::size_t attempts=0;data.d.sz>0;++attempts){require(attempts<=s.packets.size()+1,"dav1d send budget");auto prior=data.d.sz;const int rc=dav1d_send_data(d.ctx,&data.d);require(rc==0 || rc==DAV1D_ERR(EAGAIN),"dav1d send");const auto n=drain();require(data.d.sz<prior || n>0,"dav1d no progress");}
    }
    drain();require(frames.size()==s.packets.size(),"dav1d visible count");return frames;
}
int main(int argc,char** argv) {
    try {
        require(argc==2 || argc==3,"usage: native_decode_probe INPUT.ivf [EXPECTED.yuv]");
        const auto raw=read_file(argv[1],file_cap);const auto s=parse_ivf(raw);
        const auto a=decode_aom(s),d=decode_dav(s);
        Bytes expected;if(argc==3)expected=read_file(argv[2],decoded_cap);
        std::size_t offset=0;
        for(std::size_t i=0;i<a.size();++i){
            require(a[i]==d[i],"decoded frame mismatch");
            if(argc==3){require(offset<=expected.size() && a[i].size()<=expected.size()-offset,"expected size");require(std::equal(a[i].begin(),a[i].end(),expected.begin()+static_cast<std::ptrdiff_t>(offset)),"expected frame mismatch");}
            offset+=a[i].size();
        }
        require(argc!=3 || offset==expected.size(),"expected trailing bytes");
        std::cout<<"NATIVE_DUAL_DECODE_PASS frames="<<a.size()<<" bytes="<<offset<<" expected="<<(argc==3?"matched":"not_supplied")<<" aom="<<aom_codec_version_str()<<" dav1d="<<dav1d_version()<<'\n';
        return 0;
    }catch(const std::exception& e){std::cerr<<"REJECT "<<e.what()<<'\n';return 1;}
}
