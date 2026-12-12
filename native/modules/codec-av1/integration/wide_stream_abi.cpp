#include "wide_stream_abi.h"
#include <array>
#include <memory>
#include <new>
#include <thread>
#include <vector>

namespace {
constexpr size_t frame_bytes=1920*1080*3/2,packet_cap=16*1024*1024;
}
struct r5_wide_packet {
    std::vector<uint8_t> bytes;
    int64_t pts{};
    uint32_t key{};
};
struct r5_wide_stream {
    r5_wide_config config{};
    std::thread::id owner=std::this_thread::get_id();
    std::vector<uint8_t> input;
    std::array<std::unique_ptr<r5_wide_packet>,4> staged{},ready{};
    uint32_t submitted{},group{},used{},emitted{},read{},count{};
    bool active{},bad_emit{},failed{},flushed{};
};
namespace {
bool owner(const r5_wide_stream* s){return s&&s->owner==std::this_thread::get_id()&&!s->active;}
uint32_t next_size(uint32_t remaining){
    // Same partition as wide_pipeline.stream_groups: 9 => 4,3,2.
    return remaining==5?3:remaining>=4?4:remaining;
}
int emit(void* opaque,const uint8_t* data,size_t size,uint32_t index,uint32_t key){
    auto* s=static_cast<r5_wide_stream*>(opaque);
    if(!s||s->owner!=std::this_thread::get_id()||!s->active)return R5_WIDE_INVALID;
    if(s->bad_emit||!data||!size||size>packet_cap||index!=s->emitted||index>=s->group||key!=uint32_t(index==0)){
        s->bad_emit=true;return R5_WIDE_INVALID;
    }
    try{
        auto p=std::make_unique<r5_wide_packet>();
        p->bytes.assign(data,data+size);p->pts=s->submitted-s->group+index;p->key=key;
        s->staged[index]=std::move(p);++s->emitted;return R5_WIDE_OK;
    }catch(...){s->bad_emit=true;return R5_WIDE_NOMEM;}
}
int fail(r5_wide_stream* s,int result){
    s->failed=true;s->active=false;s->input.clear();
    for(auto& p:s->staged)p.reset();
    for(auto& p:s->ready)p.reset();
    s->count=s->read=0;return result;
}
}
extern "C" uint32_t r5_wide_stream_abi(){return 1;}
extern "C" int r5_wide_stream_create(const r5_wide_config* c,r5_wide_stream** out){
    if(!c||c->struct_size!=sizeof(*c)||!c->encode||c->frames<8||c->frames>36000||!out||*out)return R5_WIDE_INVALID;
    try{
        auto s=std::make_unique<r5_wide_stream>();s->config=*c;s->group=next_size(c->frames);
        s->input.reserve(4*frame_bytes);*out=s.release();return R5_WIDE_OK;
    }catch(const std::bad_alloc&){return R5_WIDE_NOMEM;}catch(...){return R5_WIDE_FAILED;}
}
extern "C" int r5_wide_stream_submit(r5_wide_stream* s,const uint8_t* input,size_t length,int64_t pts){
    if(!owner(s))return R5_WIDE_INVALID;
    if(s->failed)return R5_WIDE_FAILED;
    if(s->flushed||s->submitted>=s->config.frames||!input||length!=frame_bytes||pts!=s->submitted)return R5_WIDE_INVALID;
    if(s->read<s->count)return R5_WIDE_AGAIN;
    try{
        s->input.insert(s->input.end(),input,input+length);++s->submitted;++s->used;
        if(s->used<s->group)return R5_WIDE_OK;
        s->active=true;s->bad_emit=false;s->emitted=0;
        int rc=s->config.encode(s->config.opaque,s->input.data(),s->input.size(),s->group,
                                s->submitted-s->group,emit,s);
        s->active=false;
        if(rc!=R5_WIDE_OK||s->bad_emit||s->emitted!=s->group)return fail(s,R5_WIDE_FAILED);
        s->ready=std::move(s->staged);s->count=s->group;s->read=0;s->used=0;s->input.clear();
        s->group=next_size(s->config.frames-s->submitted);return R5_WIDE_OK;
    }catch(const std::bad_alloc&){return fail(s,R5_WIDE_NOMEM);}catch(...){return fail(s,R5_WIDE_FAILED);}
}
extern "C" int r5_wide_stream_receive(r5_wide_stream* s,r5_wide_packet** out){
    if(!owner(s)||!out||*out)return R5_WIDE_INVALID;
    if(s->failed)return R5_WIDE_FAILED;
    if(s->read<s->count){*out=s->ready[s->read++].release();return R5_WIDE_OK;}
    return s->flushed?R5_WIDE_EOF:R5_WIDE_AGAIN;
}
extern "C" int r5_wide_stream_flush(r5_wide_stream* s){
    if(!owner(s))return R5_WIDE_INVALID;
    if(s->failed)return R5_WIDE_FAILED;
    if(s->submitted!=s->config.frames||s->used)return R5_WIDE_INVALID;
    s->flushed=true;return R5_WIDE_OK;
}
extern "C" void r5_wide_stream_destroy(r5_wide_stream* s){if(owner(s))delete s;}
extern "C" int r5_wide_packet_get_view(const r5_wide_packet* p,r5_wide_packet_view* out){
    if(!p||!out)return R5_WIDE_INVALID;
    *out={p->bytes.data(),p->bytes.size(),p->pts,p->pts,1,p->key};return R5_WIDE_OK;
}
extern "C" void r5_wide_packet_destroy(r5_wide_packet* p){delete p;}
