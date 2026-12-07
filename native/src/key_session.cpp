#include "gav1/encoder.h"
#include "gav1/key_encoder.hpp"
#include <memory>
#include <string>
#include <new>
#include <cstring>
struct PacketDeleter {void operator()(gav1_packet* p)const noexcept{gav1_packet_destroy(p);}};
struct gav1_key_session {
    gav1_encoder_config config{};
    std::string algorithm;
    std::unique_ptr<gav1_packet,PacketDeleter> packet;
    bool submitted{},flushed{},failed{};
};
extern "C" gav1_status gav1_key_session_create(const gav1_encoder_config* cfg,const char* algorithm,gav1_key_session** out){
    if(!out||*out||!algorithm||!*algorithm)return GAV1_INVALID;
    auto status=gav1_encoder_config_validate(cfg);if(status!=GAV1_OK)return status;
    if(cfg->gop!=1)return GAV1_UNSUPPORTED;
    try{
        auto s=std::make_unique<gav1_key_session>();s->config=*cfg;s->algorithm=algorithm;
        *out=s.release();return GAV1_OK;
    }catch(const std::bad_alloc&){return GAV1_NO_MEMORY;}catch(...){return GAV1_INVALID;}
}
extern "C" gav1_status gav1_key_session_submit(gav1_key_session* s,const uint8_t* input,size_t length,int64_t pts){
    if(!s)return GAV1_INVALID;
    if(s->failed)return GAV1_EXECUTION_FAILED;
    if(s->flushed||s->submitted||!input||pts<0||length!=size_t(s->config.width)*s->config.height*3/2)return GAV1_INVALID;
    try{
        auto k=gav1::encode_key(s->config.width,s->config.height,{input,length},s->algorithm.c_str(),false);
        gav1_packet* p=nullptr;auto result=gav1_packet_create(k.packet.data(),k.packet.size(),pts,pts,1,1,&p);
        if(result!=GAV1_OK){s->failed=true;return result;}
        s->packet.reset(p);s->submitted=true;return GAV1_OK;
    }catch(const std::bad_alloc&){s->failed=true;return GAV1_NO_MEMORY;}
    catch(...){s->failed=true;return GAV1_EXECUTION_FAILED;}
}
extern "C" gav1_status gav1_key_session_receive(gav1_key_session* s,gav1_packet** out){
    if(!s||!out||*out)return GAV1_INVALID;
    if(s->failed)return GAV1_EXECUTION_FAILED;
    if(s->packet){*out=s->packet.release();return GAV1_OK;}
    return s->flushed?GAV1_EOF:GAV1_AGAIN;
}
extern "C" gav1_status gav1_key_session_flush(gav1_key_session* s){
    if(!s)return GAV1_INVALID;
    if(s->failed)return GAV1_EXECUTION_FAILED;
    s->flushed=true;return GAV1_OK;
}
extern "C" void gav1_key_session_destroy(gav1_key_session* s){delete s;}
