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
struct Wire {std::vector<uint8_t> input;std::vector<unsigned> offsets,pixels,ids;size_t output_bytes{};};
inline Wire pack_sparse(std::span<const Block> blocks,size_t capacity){
    if(!capacity||capacity>64||blocks.empty()||blocks.size()>capacity)throw std::invalid_argument("batch extent");
    Wire w;
    for(auto& b:blocks){
        unsigned n=b.coeff.tx_size,p=n*n,t=std::min(n,32u);std::array<int32_t,1024> dense{};
        if((n!=16&&n!=32&&n!=64)||!b.qindex||b.qindex>255||b.source.size()!=p||b.prediction.size()!=p||gav1_coeff_unpack(&b.coeff,dense.data(),t*t)!=GAV1_OK)throw std::invalid_argument("sparse block");
        if(std::find(w.ids.begin(),w.ids.end(),b.ordinal)!=w.ids.end())throw std::invalid_argument("duplicate ordinal");
        w.ids.push_back(b.ordinal);w.pixels.push_back(p);w.offsets.push_back(w.input.size());w.offsets.push_back(w.output_bytes);
        std::array<int32_t,20> h{};h[0]=n;h[1]=b.qindex;std::memcpy(&h[2],&b.ordinal,4);h[3]=b.coeff.eob;for(unsigned k=0;k<16;++k)h[4+k]=b.coeff.scan[k];
        auto at=w.input.size();w.input.resize(at+80+2*p);
        std::memcpy(w.input.data()+at,h.data(),80);std::memcpy(w.input.data()+at+80,b.source.data(),p);std::memcpy(w.input.data()+at+80+p,b.prediction.data(),p);w.output_bytes+=12+p;
    }
    return w;
}
}
