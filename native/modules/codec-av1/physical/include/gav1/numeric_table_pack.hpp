#pragma once
#include <cstddef>
#include <cstdint>
#include <cstring>
#include <span>
#include <stdexcept>
#include <vector>
namespace gav1 {
struct NumericTablePack {
 std::vector<uint8_t> bytes;
 uint64_t table{},basis{},norm{};
};
inline NumericTablePack pack_numeric_tables(std::span<const int> levels,
    std::span<const int> bases,std::span<const int64_t> norms,bool inter_only=false){
 static_assert(sizeof(int)==4&&sizeof(int64_t)==8);
 if(levels.size()!=3*4095||bases.size()!=15*(256+1024+4096)||norms.size()!=45)
  throw std::invalid_argument("numeric table extents");
 for(unsigned sh=0;sh<3;++sh){
  const auto* t=levels.data()+sh*4095;
  if(t[0]<=1||t[0]>2047||(!inter_only&&(t[1]>-255||t[1+2*(t[0]-1)]<255)))
   throw std::invalid_argument("numeric level coverage");
  if(inter_only){
   bool zero=false;
   for(int j=0;j<t[0];++j){const int r=t[1+2*j],q=t[2+2*j];
    if(r<-256||r>256||q<-1023||q>1023)throw std::invalid_argument("inter level domain");
    zero|=r==0&&q==0;
   }
   if(!zero)throw std::invalid_argument("inter zero candidate");
  }
  for(int j=1;j<t[0];++j){
   const auto gap=int64_t(t[1+2*j])-t[1+2*(j-1)];
   if(gap<=0||(!inter_only&&gap>int(4>>sh)))throw std::invalid_argument("numeric level gap");
  }
 }
 NumericTablePack r;
 auto append=[&](auto values){
  while(r.bytes.size()%8)r.bytes.push_back(0);
  const auto offset=r.bytes.size();
  r.bytes.resize(offset+values.size_bytes());
  std::memcpy(r.bytes.data()+offset,values.data(),values.size_bytes());
  return uint64_t(offset);
 };
 r.table=append(levels);r.basis=append(bases);r.norm=append(norms);
 return r;
}
}
