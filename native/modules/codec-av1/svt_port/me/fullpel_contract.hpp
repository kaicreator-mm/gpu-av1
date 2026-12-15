#pragma once
// Fullpel square partition order: 64 leaves (8x8), 16 (16x16), 4 (32x32), 1 (64x64).
#include <stdint.h>
namespace r9full {
struct Search{uint32_t so,ro,ss,rs,sw,sh,sub;int32_t ox,oy;};
struct Best{uint32_t sad,mv;};
static_assert(sizeof(Search)==36 && sizeof(Best)==8,"fullpel ABI");
inline bool valid(const Search&q,uint64_t s,uint64_t r){
 if(!q.sw||q.sw>128||!q.sh||q.sh>128||q.sub>1||q.ss<64||q.rs<q.sw+63||
 q.ox<-32768||q.ox>32767||q.oy<-32768||q.oy>32767)return false;
 uint64_t a=uint64_t(q.so)+63ull*q.ss+64,b=uint64_t(q.ro)+(q.sh+62ull)*q.rs+q.sw+63;
 return a+7<=s&&b+7<=r&&a+7<=UINT32_MAX&&b+7<=UINT32_MAX;
}
inline uint32_t morton(uint32_t x,uint32_t y){uint32_t z=0;for(unsigned i=0;i<3;i++)z|=((x>>i)&1)<<(2*i),z|=((y>>i)&1)<<(2*i+1);return z;}
inline void reference(const uint8_t*s,const uint8_t*r,Search q,Best* best){
 for(uint32_t y=0;y<q.sh;y++)for(uint32_t x=0;x<q.sw;x++){
  uint32_t v[85]{},mv=(uint32_t(uint16_t(q.oy+int32_t(y)))<<16)|uint16_t(q.ox+int32_t(x));
  for(uint32_t by=0;by<8;by++)for(uint32_t bx=0;bx<8;bx++){
   unsigned sad=0;for(unsigned a=0;a<8;a+=q.sub?2:1)for(unsigned b=0;b<8;b++){
    int d=int(s[q.so+(8*by+a)*q.ss+8*bx+b])-int(r[q.ro+(y+8*by+a)*q.rs+x+8*bx+b]);sad+=d<0?-d:d;
   }v[morton(bx,by)]=sad*(q.sub?2:1);
  }
  for(unsigned i=0;i<16;i++)for(unsigned j=0;j<4;j++)v[64+i]+=v[4*i+j];
  for(unsigned i=0;i<4;i++)for(unsigned j=0;j<4;j++)v[80+i]+=v[64+4*i+j];
  for(unsigned i=0;i<4;i++)v[84]+=v[80+i];
  for(unsigned i=0;i<85;i++)if(v[i]<best[i].sad)best[i]={v[i],mv};
 }
}
} // namespace r9full
