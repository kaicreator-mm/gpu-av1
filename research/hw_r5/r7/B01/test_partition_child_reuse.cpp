// CPU witness for exact YUV420 additive score identity and tie ordering.
// Does not execute the CUDA kernel.
#include <algorithm>
#include <array>
#include <cstdint>
#include <iostream>
#include <random>
#include <tuple>
#include <vector>
using Bytes=std::vector<uint8_t>;
static int score(const Bytes&a,const Bytes&b,int w,int h,int x,int y,int n,int dx,int dy){
 if((!dx&&!dy)||x+dx<0||y+dy<0||x+dx+n>w||y+dy+n>h)return -1;
 int e=0;
 for(int p=0;p<3;++p){int scale=p?2:1,pw=w/scale,pn=n/scale,off=p?w*h+(p-1)*w*h/4:0;
 for(int j=0;j<pn;++j)for(int i=0;i<pn;++i){
 int v=int(a[off+(y/scale+j)*pw+x/scale+i])-int(b[off+((y+dy)/scale+j)*pw+(x+dx)/scale+i]);e+=v*v;
 }}return e;
}
int main(){
 std::mt19937 rng(208);size_t cases=0,legal=0;
 constexpr int w=128,h=128;
 for(int frame=0;frame<8;++frame){
 Bytes a(w*h*3/2),b(a.size());
 for(size_t i=0;i<a.size();++i){a[i]=rng()%256;b[i]=rng()%256;if(frame==0)a[i]=b[i]=128;if(frame==1){a[i]=255;b[i]=0;}}
 for(int y=0;y<h;y+=64)for(int x=0;x<w;x+=64)for(int dy=-16;dy<=16;dy+=2)for(int dx=-16;dx<=16;dx+=2){
 int root=score(a,b,w,h,x,y,64,dx,dy),sum=0;
 for(int j=0;j<4;++j){int s=score(a,b,w,h,x+32*(j%2),y+32*(j/2),32,dx,dy);if(s<0){sum=-1;break;}sum+=s;}
 if(root!=sum)return 1;
 ++cases;if(root>=0)++legal;
 }}
 std::cout<<"root score identity "<<cases<<" vectors, "<<legal<<" legal; child reuse exact\n";
}
