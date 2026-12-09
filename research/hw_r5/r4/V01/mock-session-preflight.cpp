// Local lifecycle check only. Not a codec, bitstream or numerical oracle.
#include "gav1/key_encoder.hpp"
#include <algorithm>
#include <stdexcept>
#include <string_view>
namespace gav1 {
KeyOutput encode_key(uint32_t w,uint32_t h,std::span<const uint8_t> in,const char* alg,bool diagnostics,bool retain){
    if(std::string_view(alg)!="mock"||in.size()!=size_t(w)*h*3/2)throw std::runtime_error("fixture fault");
    KeyOutput o;o.packet={1,2,3};o.tile={3};o.canonical={4};o.proposals={5};o.sb=1;
    if(diagnostics||retain)o.visible_recon.assign(in.size(),7);
    return o;
}
KeyOutput encode_global_p(uint32_t w,uint32_t h,std::span<const uint8_t> in,std::span<const uint8_t> ref,const char* alg,bool diagnostics,bool continuous){
    if(std::string_view(alg)!="mock"||in.size()!=size_t(w)*h*3/2||ref.size()!=in.size()||!std::all_of(ref.begin(),ref.end(),[](auto x){return x==7;})||!diagnostics||continuous)throw std::runtime_error("fixture reference or strategy fault");
    KeyOutput o;o.packet={6,7,8};o.tile={8};o.canonical={9};o.proposals={10};o.sb=1;o.visible_recon.assign(in.size(),11);return o;
}
}
