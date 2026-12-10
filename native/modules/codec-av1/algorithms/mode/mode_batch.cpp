#include "mode_batch.hpp"
#include <algorithm>
#include <array>
#include <cstdlib>
#include <tuple>
extern "C" int r5_mode_rank(unsigned size,unsigned count,unsigned k,
 const uint8_t* source,size_t source_bytes,const uint8_t* predictions,size_t prediction_bytes,
 const int32_t* vectors,size_t vector_count,uint32_t* scores,size_t score_count,
 uint32_t* indices,size_t index_count) noexcept {
    if((size!=32&&size!=64)||count<1||count>16||(k!=2&&k!=4&&k!=8&&k!=16))return -1;
    const size_t extent=size*size*3/2;
    const unsigned retained=std::min(count,k);
    if(!source||!predictions||!vectors||!scores||!indices||source_bytes!=extent||
       prediction_bytes!=extent*count||vector_count!=2*count||score_count!=count||index_count!=retained||
       vectors[0]||vectors[1])return -1;
    for(unsigned i=0;i<count;++i){
        for(unsigned j=0;j<2;++j)if(vectors[2*i+j]<-128||vectors[2*i+j]>128||vectors[2*i+j]%4)return -1;
        for(unsigned j=0;j<i;++j)if(vectors[2*i]==vectors[2*j]&&vectors[2*i+1]==vectors[2*j+1])return -1;
    }
    std::array<uint32_t,16> costs{},order{};
    for(unsigned i=0;i<count;++i)order[i]=i;
    // Same sampled YUV SAD policy as regional_mode; candidate planes independent.
    size_t off=0;
    for(unsigned plane=0;plane<3;++plane){
        const unsigned n=plane?size/2:size;
        for(unsigned y=0;y<n;y+=4)for(unsigned x=0;x<n;x+=4){
            const size_t at=off+y*n+x;
            for(unsigned c=0;c<count;++c)costs[c]+=std::abs(int(source[at])-int(predictions[c*extent+at]));
        }
        off+=n*n;
    }
    auto key=[&](unsigned i){return std::tuple(costs[i],std::abs(vectors[2*i])+std::abs(vectors[2*i+1]),vectors[2*i],vectors[2*i+1]);};
    // Bounded insertion sort: at most fifteen movable entries, explicit zero fixed.
    for(unsigned i=2;i<count;++i){
        const auto v=order[i];unsigned j=i;
        while(j>1&&key(v)<key(order[j-1])){order[j]=order[j-1];--j;}
        order[j]=v;
    }
    std::copy_n(costs.begin(),count,scores);
    std::copy_n(order.begin(),retained,indices);
    return int(retained);
}
