#pragma once
#include "gav1/data.h"
#include <algorithm>
#include <array>
#include <cstdint>
#include <cstring>
#include <span>
#include <stdexcept>
#include <vector>
namespace gav1::r5::tx {
struct Block {gav1_sparse_coeff coeff{};uint32_t qindex{},ordinal{};std::span<const uint8_t> source,prediction;};
struct Result {uint32_t ordinal{},status{};int32_t sse{-1};std::vector<uint8_t> recon;bool operator==(const Result&)const=default;};
struct Layout {std::array<unsigned,128> offsets{};std::array<unsigned,64> pixels{},ids{};size_t count{},input_bytes{},output_bytes{};};
inline Layout plan_sparse(std::span<const Block> blocks,size_t capacity){
    if(!capacity||capacity>64||blocks.empty()||blocks.size()>capacity)throw std::invalid_argument("batch extent");
    Layout w;w.count=blocks.size();
    for(size_t i=0;i<blocks.size();++i){
        auto& b=blocks[i];unsigned n=b.coeff.tx_size,p=n*n,t=std::min(n,32u);std::array<int32_t,1024> dense{};
        if((n!=16&&n!=32&&n!=64)||!b.qindex||b.qindex>255||b.source.size()!=p||b.prediction.size()!=p||gav1_coeff_unpack(&b.coeff,dense.data(),t*t)!=GAV1_OK)throw std::invalid_argument("sparse block");
        if(std::find(w.ids.begin(),w.ids.begin()+i,b.ordinal)!=w.ids.begin()+i)throw std::invalid_argument("duplicate ordinal");
        w.ids[i]=b.ordinal;w.pixels[i]=p;w.offsets[2*i]=w.input_bytes;w.offsets[2*i+1]=w.output_bytes;
        w.input_bytes+=80+2*p;w.output_bytes+=12+p;
    }
    return w;
}
// Entire batch validated before writing. Direct into the caller's admitted staging.
inline Layout pack_sparse_into(std::span<const Block> blocks,size_t capacity,std::span<uint8_t> in,std::span<unsigned> offsets){
    auto w=plan_sparse(blocks,capacity);
    if(in.size()<w.input_bytes||offsets.size()<2*w.count)throw std::invalid_argument("staging extent");
    for(size_t i=0;i<blocks.size();++i){
        auto& b=blocks[i];auto at=w.offsets[2*i],p=w.pixels[i];
        std::array<int32_t,20> h{};h[0]=b.coeff.tx_size;h[1]=b.qindex;std::memcpy(&h[2],&b.ordinal,4);h[3]=b.coeff.eob;for(unsigned k=0;k<16;++k)h[4+k]=b.coeff.scan[k];
        std::memcpy(in.data()+at,h.data(),80);std::memcpy(in.data()+at+80,b.source.data(),p);std::memcpy(in.data()+at+80+p,b.prediction.data(),p);
    }
    std::copy_n(w.offsets.begin(),2*w.count,offsets.begin());return w;
}
// Caller retains result capacity through completion; validate the entire wire
// before publishing any result. Error records never expose reconstruction.
inline void unpack_sparse_into(const Layout& w,std::span<const uint8_t> raw,std::span<Result> results){
    if(!w.count||w.count>64||results.size()!=w.count||raw.size()!=w.output_bytes)throw std::invalid_argument("result extent");
    std::array<uint32_t,64> statuses{};std::array<int32_t,64> scores{};size_t extent=0;
    for(size_t i=0;i<w.count;++i){
        auto p=w.pixels[i];unsigned n=p==256?16:p==1024?32:p==4096?64:0;
        if(!n||w.offsets[2*i+1]!=extent||extent>raw.size()||raw.size()-extent<12+p||results[i].recon.capacity()<p)throw std::invalid_argument("result layout/capacity");
        auto* q=raw.data()+extent;uint32_t ordinal;std::memcpy(&ordinal,q,4);std::memcpy(&statuses[i],q+4,4);std::memcpy(&scores[i],q+8,4);
        if(ordinal!=w.ids[i])throw std::invalid_argument("result ordinal");
        if(!statuses[i]){
            if(scores[i]<0||uint32_t(scores[i])>p*65025)throw std::invalid_argument("SSE bound");
        }else{
            auto error=statuses[i]-1,axis=error/(64*4096),vec=(error%(64*4096))/4096,rem=error%4096;
            if(scores[i]!=-1||axis>1||vec>=n||rem<1||(rem-1)/128<2||(rem-1)/128>30)throw std::invalid_argument("arithmetic status");
        }
        extent+=12+p;
    }
    if(extent!=raw.size())throw std::invalid_argument("result trailing bytes");
    for(size_t i=0;i<w.count;++i){
        auto& r=results[i];r.ordinal=w.ids[i];r.status=statuses[i];r.sse=scores[i];
        auto* q=raw.data()+w.offsets[2*i+1];r.recon.resize(r.status?0:w.pixels[i]);if(!r.status)std::memcpy(r.recon.data(),q+12,r.recon.size());
    }
}
struct Wire {std::vector<uint8_t> input;std::vector<unsigned> offsets,pixels,ids;size_t output_bytes{};};
// Convenience host fixture, not the device path.
inline Wire pack_sparse(std::span<const Block> blocks,size_t capacity){
    auto plan=plan_sparse(blocks,capacity);Wire w;w.input.resize(plan.input_bytes);w.offsets.resize(2*plan.count);
    auto packed=pack_sparse_into(blocks,capacity,w.input,w.offsets);
    w.pixels.assign(packed.pixels.begin(),packed.pixels.begin()+packed.count);w.ids.assign(packed.ids.begin(),packed.ids.begin()+packed.count);w.output_bytes=packed.output_bytes;return w;
}
}
