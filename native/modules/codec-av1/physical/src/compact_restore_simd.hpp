#pragma once
#include <algorithm>
#include <cstdint>
#include <immintrin.h>
#include <stdexcept>

namespace gav1::compact_research {
// All TX shapes have full 16-pixel rows. SSE2 is mandatory on x86-64.
// Saturating byte arithmetic gives precisely clamp(ref+delta,0,255).
// One traversal writes the candidate and independently verifies its SSE.
// Per-lane accumulation is bounded by 4096*65025 (<2^31).
inline uint64_t restore_sse(const uint8_t* source,const uint8_t* prediction,
        unsigned stride,unsigned n,int delta,uint8_t* output,bool implicit){
    if((n!=16&&n!=32&&n!=64)||stride<n||delta<-256||delta>256)
        throw std::invalid_argument("compact SIMD shape");
    const auto zero=_mm_setzero_si128();
    const auto adjustment=_mm_set1_epi8(static_cast<char>(std::min(255,delta<0?-delta:delta)));
    __m128i total=zero;
    for(unsigned y=0;y<n;++y){
        const auto* s=source+y*stride;
        const auto* p=prediction+y*(implicit?stride:n);
        auto* o=output+y*n;
        for(unsigned x=0;x<n;x+=16){
            const auto raw=_mm_loadu_si128(reinterpret_cast<const __m128i*>(s+x));
            auto recon=_mm_loadu_si128(reinterpret_cast<const __m128i*>(p+x));
            if(implicit)recon=delta<0?_mm_subs_epu8(recon,adjustment):_mm_adds_epu8(recon,adjustment);
            _mm_storeu_si128(reinterpret_cast<__m128i*>(o+x),recon);
            const auto lo=_mm_sub_epi16(_mm_unpacklo_epi8(raw,zero),_mm_unpacklo_epi8(recon,zero));
            const auto hi=_mm_sub_epi16(_mm_unpackhi_epi8(raw,zero),_mm_unpackhi_epi8(recon,zero));
            total=_mm_add_epi32(total,_mm_add_epi32(_mm_madd_epi16(lo,lo),_mm_madd_epi16(hi,hi)));
        }
    }
    alignas(16) uint32_t lanes[4];_mm_store_si128(reinterpret_cast<__m128i*>(lanes),total);
    return uint64_t(lanes[0])+lanes[1]+lanes[2]+lanes[3];
}
}
