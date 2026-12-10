#include "frame_layout.hpp"
#include <iostream>
#include <stdexcept>
#include <vector>
#include <algorithm>
using namespace gav1::r5;
unsigned checks=0;
void need(bool v){++checks;if(!v)throw std::runtime_error("assertion failed");}
template<class F> void reject(F f){bool r=false;try{f();}catch(const std::exception&){r=true;}need(r);}
int main(){
    for(auto w:{640u,1920u})for(auto h:{384u,1080u,1088u})for(auto align:{32u,128u,256u}){
        auto f=frame_storage420(w,h,align);
        need(f.active_bytes==uint64_t(w)*h*3/2);need(f.bytes>=f.active_bytes);
        std::vector<uint8_t> src(f.active_bytes),dst(f.bytes,0xee),out(f.active_bytes);
        for(size_t i=0;i<src.size();++i)src[i]=uint8_t(i*17+3);
        size_t cursor=0;uint64_t prior_end=0;
        for(unsigned i=0;i<3;++i){
            auto p=f.planes[i];need(p.offset==prior_end&&p.pitch%align==0&&p.offset%align==0);
            for(uint64_t row=0;row<p.rows;){
                auto n=std::min<uint64_t>(17,p.rows-row);auto t=transfer_rows(f,i,row,n);
                need(t.active_bytes==p.width*n&&t.pitch==p.pitch&&t.offset==p.offset+row*p.pitch);
                for(uint64_t j=0;j<n;++j){auto d=dst.begin()+t.offset+j*t.pitch;std::copy_n(src.begin()+cursor,t.row_bytes,d);std::copy_n(d,t.row_bytes,out.begin()+cursor);cursor+=t.row_bytes;}
                row+=n;
            }
            for(uint64_t row=0;row<p.rows;++row)for(uint64_t x=p.width;x<p.pitch;++x)
                if(dst[p.offset+row*p.pitch+x]!=0xee)throw std::runtime_error("padding modified");
            prior_end=p.offset+p.pitch*p.rows;
        }
        need(prior_end==f.bytes&&cursor==f.active_bytes&&src==out);
        size_t plane_base=0;
        for(unsigned i=0;i<3;++i){
            auto p=f.planes[i];
            for(auto rect:std::array<std::array<uint64_t,4>,4>{{{0,0,16,16},{p.width-17,p.rows-19,17,19},{p.width/3,p.rows/4,32,24},{0,0,p.width,p.rows}}}){
                auto [x,y,rw,rh]=rect;auto r=region_read(f,i,x,y,rw,rh);
                need(r.offset==p.offset+y*p.pitch&&r.transfer_bytes==rh*p.pitch&&r.active_bytes==rw*rh);
                std::vector<uint8_t> got(r.active_bytes,0x55),expected;
                for(uint64_t j=0;j<rh;++j){auto pos=plane_base+(y+j)*p.width+x;expected.insert(expected.end(),src.begin()+pos,src.begin()+pos+rw);}
                unpack_region(r,{dst.data()+r.offset,size_t(r.transfer_bytes)},got);need(got==expected);
                auto old=got;reject([&]{unpack_region(r,{dst.data()+r.offset,size_t(r.transfer_bytes-1)},got);});need(got==old);
            }
            reject([&]{region_read(f,i,p.width,0,1,1);});reject([&]{region_read(f,i,0,p.rows,1,1);});
            reject([&]{region_read(f,i,0,0,UINT64_MAX,1);});reject([&]{region_read(f,i,0,0,1,0);});plane_base+=p.width*p.rows;
        }
        auto c=frame_pool_charge(f,3,2,2,4096,f.bytes*5+4096,f.active_bytes*2,4096);
        need(c.device_bytes==f.bytes*5+4096&&c.pinned_bytes==f.active_bytes*2&&c.scratch_bytes==4096);
        reject([&]{frame_pool_charge(f,3,2,2,4096,c.device_bytes-1,c.pinned_bytes,4096);});
        reject([&]{frame_pool_charge(f,3,2,2,4096,c.device_bytes,c.pinned_bytes-1,4096);});
        reject([&]{frame_pool_charge(f,3,2,2,4096,c.device_bytes,c.pinned_bytes,4095);});
        reject([&]{transfer_rows(f,0,h-1,2);});
    }
    reject([]{frame_storage420(1921,1080);});reject([]{frame_storage420(640,383);});reject([]{frame_storage420(0,384);});
    reject([]{frame_storage420(640,384,96);});reject([]{frame_storage420(640,384,8192);});
    auto f=frame_storage420(1920,1080);reject([&]{transfer_rows(f,3,0,1);});reject([&]{transfer_rows(f,0,0,0);});
    reject([&]{frame_pool_charge(f,1,2,1,0,UINT64_MAX,UINT64_MAX,UINT64_MAX);});
    reject([&]{frame_pool_charge(f,2,2,5,0,UINT64_MAX,UINT64_MAX,UINT64_MAX);});
    reject([]{checked_mul(UINT64_MAX,2);});reject([]{checked_add(UINT64_MAX,1);});
    std::cout<<"B01_FRAME_LAYOUT checks="<<checks<<" geometries=18 host_active_byte_roundtrips=18 region_roundtrips=216 PASS\n";
}
