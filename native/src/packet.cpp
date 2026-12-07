#include "gav1/encoder.h"
#include <vector>
#include <new>
#include <memory>
struct gav1_packet {std::vector<uint8_t> payload;gav1_packet_view view{};};
extern "C" gav1_status gav1_encoder_config_validate(const gav1_encoder_config *c){
    if(!c||c->struct_size!=sizeof(*c))return GAV1_INVALID;
    bool small=c->width==640&&c->height==384,large=c->width==1920&&c->height==1080;
    if(!(small||large)||c->fps_num!=30||c->fps_den!=1||c->qindex!=208||c->strategy!=1||
       c->gop<1||c->gop>(small?8u:4u))return GAV1_UNSUPPORTED;
    return GAV1_OK;
}
extern "C" gav1_status gav1_packet_create(const uint8_t *data,size_t size,int64_t pts,int64_t dts,uint32_t duration,uint32_t key,gav1_packet **out){
    if(!out||*out||!data||!size||size>50000||pts<0||dts!=pts||duration!=1||key>1)return GAV1_INVALID;
    try{auto p=std::make_unique<gav1_packet>();p->payload.assign(data,data+size);
        p->view={p->payload.data(),size,pts,dts,duration,key};*out=p.release();return GAV1_OK;}
    catch(const std::bad_alloc&){return GAV1_NO_MEMORY;}catch(...){return GAV1_INVALID;}
}
extern "C" gav1_status gav1_packet_get_view(const gav1_packet *p,gav1_packet_view *out){if(!p||!out)return GAV1_INVALID;*out=p->view;return GAV1_OK;}
extern "C" void gav1_packet_destroy(gav1_packet *p){delete p;}
