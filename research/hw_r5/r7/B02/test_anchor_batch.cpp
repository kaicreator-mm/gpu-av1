#include <array>
#include <cstdint>
#include <cstddef>
#include <iostream>
#include <vector>
#include "anchor_batch.cpp"
extern "C" void* r6_anchor_plan_create(int,int,const int*,const int64_t*) noexcept;
extern "C" void r6_anchor_plan_destroy(void*) noexcept;
int main(){
 constexpr int n=16,c=n*n;std::vector<int> basis(15*c,1);std::array<int64_t,15> norms;norms.fill(c);
 void* plan=r6_anchor_plan_create(n,208,basis.data(),norms.data());if(!plan)return 77;
 std::array<uint8_t,c> src{},pred{};for(int i=0;i<c;++i){src[i]=i;pred[i]=255-i;}
 int pairs[]={0,0,4,1,-4,-1};
 std::array<int,64> choices{},status{};std::array<int64_t,64> sse{};
 std::array<std::array<uint8_t,c>,64> rec{};
 std::array<std::array<int,15>,64> ac{};
 std::array<R7AnchorItem,64> items{};
 for(int i=0;i<64;++i)items[i]={src.data(),pred.data(),pairs,3,&choices[i],&sse[i],rec[i].data(),ac[i].data()};
 if(r7_anchor_batch(plan,n,208,items.data(),64,status.data()))return 1;
 int ch=-1;int64_t se=-1;std::array<uint8_t,c> rr{};std::array<int,15> aa{};
 if(r6_anchor_inter(plan,n,208,src.data(),pred.data(),pairs,3,&ch,&se,rr.data(),aa.data()))return 2;
 for(int i=0;i<64;++i)if(status[i]||choices[i]!=ch||sse[i]!=se||rec[i]!=rr||ac[i]!=aa)return 3;
 items[17].pair_count=0;choices[17]=99;
 if(r7_anchor_batch(plan,n,208,items.data(),64,status.data())||status[17]==0||choices[17]!=99)return 4;
 for(int i=0;i<64;++i)if(i!=17&&status[i])return 5;
 status.fill(123);
 if(!r7_anchor_batch(plan,n,208,items.data(),65,status.data())||status[0]!=123)return 6;
 if(!r7_anchor_batch(plan,n,208,items.data(),0,status.data()))return 7;
 r6_anchor_plan_destroy(plan);
 std::cout<<"batch64 exact; isolated invalid item; zero/oversize rejected\n";
}
