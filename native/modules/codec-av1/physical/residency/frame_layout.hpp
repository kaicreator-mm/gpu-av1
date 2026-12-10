#pragma once
#include <array>
#include <cstdint>
#include <stdexcept>
#include <limits>
#include <span>
#include <cstring>

namespace gav1::r5 {
// Storage geometry only. No allocation, version ownership, or completion
// authority: those remain with the neutral runtime and actual provider.
struct PlaneStorage { uint64_t offset{}, pitch{}, width{}, rows{}; };
struct FrameStorage { std::array<PlaneStorage,3> planes{}; uint64_t bytes{}, active_bytes{}; };
struct FramePoolCharge { uint64_t device_bytes{}, pinned_bytes{}, scratch_bytes{}; };
struct TransferRows { uint64_t offset{}, pitch{}, row_bytes{}, rows{}, active_bytes{}; };
inline uint64_t checked_add(uint64_t a,uint64_t b){
    if(b>std::numeric_limits<uint64_t>::max()-a)throw std::overflow_error("frame storage sum");
    return a+b;
}
inline uint64_t checked_mul(uint64_t a,uint64_t b){
    if(a&&b>std::numeric_limits<uint64_t>::max()/a)throw std::overflow_error("frame storage product");
    return a*b;
}
inline uint64_t align_storage(uint64_t n,uint64_t a){
    if(!a||(a&(a-1)))throw std::invalid_argument("frame storage alignment");
    return checked_add(n,a-1)&~(a-1);
}
// Common initial scope: 8-bit YUV420 even dimensions, up to 1080p coded
// extent (1088 rows). Each plane starts at an aligned byte offset.
inline FrameStorage frame_storage420(uint32_t w,uint32_t h,uint64_t alignment=128){
    if(!w||!h||w>1920||h>1088||(w&1)||(h&1)||alignment<32||alignment>4096||(alignment&(alignment-1)))
        throw std::invalid_argument("bounded 8-bit YUV420 geometry");
    FrameStorage f{};
    for(unsigned i=0;i<3;++i){
        uint64_t x=i?w/2:w,y=i?h/2:h,pitch=align_storage(x,alignment);
        f.planes[i]={f.bytes,pitch,x,y};
        f.bytes=checked_add(f.bytes,checked_mul(pitch,y));
        f.active_bytes=checked_add(f.active_bytes,checked_mul(x,y));
    }
    return f;
}
// Device original and filtered slots are physically separate. Upload slots
// are additional pinned backing. Scratch is included in device total.
inline FramePoolCharge frame_pool_charge(const FrameStorage& f,unsigned originals,unsigned filtered,unsigned uploads,
        uint64_t scratch,uint64_t device_cap,uint64_t pinned_cap,uint64_t scratch_cap){
    if(!f.bytes||!f.active_bytes||f.active_bytes>f.bytes||originals<2||originals>8||filtered<2||filtered>8||uploads<1||uploads>4)
        throw std::invalid_argument("frame pool bounds");
    const auto device=checked_add(checked_mul(f.bytes,originals+filtered),scratch);
    const auto pinned=checked_mul(f.active_bytes,uploads);
    if(device>device_cap||pinned>pinned_cap||scratch>scratch_cap)throw std::length_error("frame pool budget");
    return {device,pinned,scratch};
}
// Active rows only; copy with 2D pitch. Padding is not input/recon evidence.
inline TransferRows transfer_rows(const FrameStorage& f,unsigned plane,uint64_t first,uint64_t count){
    if(plane>=f.planes.size())throw std::invalid_argument("plane index");
    const auto p=f.planes[plane];
    if(!count||!p.width||p.width>p.pitch||first>=p.rows||count>p.rows-first)
        throw std::invalid_argument("plane rows");
    const auto offset=checked_add(p.offset,checked_mul(first,p.pitch));
    const auto end=checked_add(checked_add(offset,checked_mul(count-1,p.pitch)),p.width);
    if(end>f.bytes)throw std::invalid_argument("transfer extent");
    return {offset,p.pitch,p.width,count,checked_mul(p.width,count)};
}
// A packed rectangular readback from an immutable resident plane. Transfer
// one contiguous padded row band, then crop on the host. Charge actual
// transferred bytes (not just active rectangle); no extra device allocation.
struct RegionRead {uint64_t offset{},pitch{},x{},row_bytes{},rows{},transfer_bytes{},active_bytes{};};
inline RegionRead region_read(const FrameStorage& f,unsigned plane,uint64_t x,uint64_t y,uint64_t w,uint64_t h){
    if(plane>=f.planes.size())throw std::invalid_argument("region plane");
    const auto p=f.planes[plane];
    if(!w||!h||!p.width||p.width>p.pitch||x>=p.width||w>p.width-x||y>=p.rows||h>p.rows-y)
        throw std::invalid_argument("region bounds");
    auto offset=checked_add(p.offset,checked_mul(y,p.pitch)),bytes=checked_mul(h,p.pitch);
    if(checked_add(offset,bytes)>f.bytes)throw std::invalid_argument("region transfer extent");
    return {offset,p.pitch,x,w,h,bytes,checked_mul(w,h)};
}
inline void unpack_region(const RegionRead& r,std::span<const uint8_t> staged,std::span<uint8_t> out){
    if(!r.rows||!r.row_bytes||r.x>=r.pitch||r.row_bytes>r.pitch-r.x||
        checked_mul(r.rows,r.pitch)!=r.transfer_bytes||checked_mul(r.rows,r.row_bytes)!=r.active_bytes||
        staged.size()!=r.transfer_bytes||out.size()!=r.active_bytes)
        throw std::invalid_argument("region staging extent");
    for(uint64_t y=0;y<r.rows;++y)std::memcpy(out.data()+y*r.row_bytes,staged.data()+y*r.pitch+r.x,r.row_bytes);
}
}
