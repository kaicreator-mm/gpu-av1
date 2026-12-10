#include "mode_batch.hpp"
#include <array>
#include <iostream>
#include <stdexcept>
#include <vector>
void need(bool b){if(!b)throw std::runtime_error("rank contract");}
int main(){try{
    unsigned checks=0;
    for(unsigned size:{32u,64u}){
        size_t e=size*size*3/2;
        std::vector<uint8_t> s(e,100),p(e*4,100);
        for(size_t j=0;j<e;++j){p[j]=90;p[e+j]=99;p[2*e+j]=99;p[3*e+j]=101;}
        std::array<int32_t,8> v{0,0,4,0,0,4,-4,0};
        std::array<uint32_t,4> scores{},idx{};
        for(unsigned k:{2u,4u,8u,16u}){
            unsigned m=std::min(k,4u);
            need(r5_mode_rank(size,4,k,s.data(),e,p.data(),p.size(),v.data(),8,scores.data(),4,idx.data(),m)==int(m));
            need(scores[0]==10*(size*size/16+2*(size/2)*(size/2)/16));need(scores[1]*10==scores[0]);need(idx[0]==0&&idx[1]==3);if(m==4)need(idx[2]==2&&idx[3]==1);
            checks+=4+(m==4);
        }
        auto old=scores;v[2]=0;v[3]=0;
        need(r5_mode_rank(size,4,4,s.data(),e,p.data(),p.size(),v.data(),8,scores.data(),4,idx.data(),4)==-1&&scores==old);++checks;
        need(r5_mode_rank(size,4,3,s.data(),e,p.data(),p.size(),v.data(),8,scores.data(),4,idx.data(),4)==-1);++checks;
    }
    std::cout<<"B03_BATCH_PASS checks="<<checks<<"\n";
}catch(const std::exception& e){std::cerr<<e.what()<<"\n";return 1;}}
