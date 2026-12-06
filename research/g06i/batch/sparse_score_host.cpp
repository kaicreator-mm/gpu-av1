#include "../../g06e/inverse.cu"
#include "sparse_score.h"
template<int N> static int host_score(int qi,const int* coeff,const unsigned char* src,unsigned stride,
    const unsigned char* pred,unsigned char* rec,int* sse){
    int matrix[5*N];*sse=-1;
    for(int r=0;r<5;++r){int e=sparse_score_row<N>(coeff,qi,r,matrix+r*N);if(e)return e;}
    int total=0;
    for(int c=0;c<N;++c){int s=0,e=sparse_score_column<N>(matrix,c,src,stride,pred,rec,s);if(e)return e;total+=s;}
    *sse=total;return 0;
}
extern "C" int sparse_score_host(int n,int qi,const int* coeff,const unsigned char* src,unsigned stride,
    const unsigned char* pred,unsigned char* rec,int* sse){
    if(qi<0||qi>255||!coeff||!src||stride<unsigned(n)||!pred||!rec||!sse)return -1;
    return n==16?host_score<16>(qi,coeff,src,stride,pred,rec,sse):
           n==32?host_score<32>(qi,coeff,src,stride,pred,rec,sse):-1;
}
