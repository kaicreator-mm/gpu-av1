#pragma once
#include <algorithm>
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <span>
#include <stdexcept>
namespace gav1 {
inline size_t resident_frame_extent(unsigned w,unsigned h){
 if(!((w==640&&h==384)||(w==1920&&h==1080)))throw std::invalid_argument("resident geometry");
 return size_t(w)*((h+63)/64*64)*3/2;
}
inline void pack_resident_frame(unsigned w,unsigned h,std::span<const uint8_t> input,std::span<uint8_t> out){
 const size_t extent=resident_frame_extent(w,h);
 if(input.size()!=size_t(w)*h*3/2||out.size()!=extent)throw std::invalid_argument("resident frame extent");
 size_t src=0,dst=0;const unsigned ph=(h+63)/64*64;
 for(unsigned p=0;p<3;++p){
  const size_t s=p?2:1,pw=w/s,vh=h/s,hh=ph/s,n=pw*vh;
  std::memcpy(out.data()+dst,input.data()+src,n);
  for(size_t j=vh;j<hh;++j)std::memcpy(out.data()+dst+j*pw,out.data()+dst+(vh-1)*pw,pw);
  src+=n;dst+=pw*hh;
 }
}
class ResidentIngressState {
 enum class State {empty,uploading,intra,inter,failed};
 State state_=State::empty;
public:
 void begin(){if(state_!=State::empty)throw std::logic_error("resident ingress busy");state_=State::uploading;}
 void prove_intra(bool proof,std::span<const uint8_t> staged,std::span<const uint8_t> declared){
  if(state_!=State::uploading||!proof||staged.empty()||staged.size()!=declared.size()||!std::equal(staged.begin(),staged.end(),declared.begin())){state_=State::failed;throw std::logic_error("resident intra identity");}state_=State::intra;
 }
 void prove_inter(bool proof,std::span<const uint8_t> staged,std::span<const uint8_t> declared){
  if(state_!=State::intra||!proof||staged.empty()||staged.size()!=declared.size()||!std::equal(staged.begin(),staged.end(),declared.begin())){state_=State::failed;throw std::logic_error("resident inter identity");}state_=State::inter;
 }
 void seal(bool proof){if(state_!=State::inter||!proof){state_=State::failed;throw std::logic_error("resident ingress seal");}state_=State::empty;}
 bool intra_ready()const noexcept{return state_==State::intra;}
 bool inter_ready()const noexcept{return state_==State::inter;}
};
}
