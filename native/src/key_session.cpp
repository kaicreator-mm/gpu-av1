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

// Separate versioned I/P controller. No change to key-only session.
struct gav1_ip_session_v1 {
    gav1_ip_config_v1 config{};
    std::string algorithm;
    std::unique_ptr<gav1_packet,PacketDeleter> packet;
    std::vector<uint8_t> reference;
    uint32_t in_gop{};
    int64_t last_pts{-1};
    bool flushed{},failed{};
};
extern "C" gav1_status gav1_ip_session_v1_create(const gav1_ip_config_v1* c,const char* algorithm,gav1_ip_session_v1** out){
    if(!c||c->struct_size!=sizeof(*c)||!out||*out||!algorithm||!*algorithm)return GAV1_INVALID;
    if(!((c->width==640&&c->height==384)||(c->width==1920&&c->height==1080))||
        c->fps_num!=30||c->fps_den!=1||c->qindex!=208||c->gop<2||c->gop>6||
        (c->profile!=GAV1_IP_V1_FIXED_GLOBALMV&&c->profile!=GAV1_IP_V1_INTEGER_SB64))return GAV1_UNSUPPORTED;
    try{
        auto s=std::make_unique<gav1_ip_session_v1>();s->config=*c;s->algorithm=algorithm;
        *out=s.release();return GAV1_OK;
    }catch(const std::bad_alloc&){return GAV1_NO_MEMORY;}catch(...){return GAV1_INVALID;}
}
extern "C" gav1_status gav1_ip_session_v1_submit(gav1_ip_session_v1* s,const uint8_t* input,size_t length,int64_t pts){
    if(!s)return GAV1_INVALID;
    if(s->failed)return GAV1_EXECUTION_FAILED;
    auto& c=s->config;
    if(s->flushed||!input||pts<0||pts<=s->last_pts||length!=size_t(c.width)*c.height*3/2)return GAV1_INVALID;
    if(s->packet)return GAV1_AGAIN;
    try{
        const bool key=s->in_gop==0;
        auto frame=key?gav1::encode_key(c.width,c.height,{input,length},s->algorithm.c_str(),false,true):
            c.profile==GAV1_IP_V1_INTEGER_SB64?gav1::encode_motion_p(c.width,c.height,{input,length},s->reference,s->algorithm.c_str(),false):
            gav1::encode_global_p(c.width,c.height,{input,length},s->reference,s->algorithm.c_str(),false,true);
        if(frame.visible_recon.size()!=length){s->failed=true;return GAV1_EXECUTION_FAILED;}
        gav1_packet* raw=nullptr;
        auto status=gav1_packet_create(frame.packet.data(),frame.packet.size(),pts,pts,1,key,&raw);
        if(status!=GAV1_OK){s->failed=true;return status;}
        // All fallible encode/packet work has completed. Publish the
        // next reference and packet together; vector swap is noexcept.
        s->reference.swap(frame.visible_recon);
        s->packet.reset(raw);s->last_pts=pts;s->in_gop=(s->in_gop+1)%c.gop;
        return GAV1_OK;
    }catch(const std::bad_alloc&){s->failed=true;return GAV1_NO_MEMORY;}
    catch(...){s->failed=true;return GAV1_EXECUTION_FAILED;}
}
extern "C" gav1_status gav1_ip_session_v1_receive(gav1_ip_session_v1* s,gav1_packet** out){
    if(!s||!out||*out)return GAV1_INVALID;
    if(s->failed)return GAV1_EXECUTION_FAILED;
    if(s->packet){*out=s->packet.release();return GAV1_OK;}
    return s->flushed?GAV1_EOF:GAV1_AGAIN;
}
extern "C" gav1_status gav1_ip_session_v1_recon(const gav1_ip_session_v1* s,const uint8_t** data,size_t* length){
    if(!s||!data||!length||*data)return GAV1_INVALID;
    if(s->failed)return GAV1_EXECUTION_FAILED;
    if(s->reference.empty())return GAV1_AGAIN;
    *data=s->reference.data();*length=s->reference.size();return GAV1_OK;
}
extern "C" gav1_status gav1_ip_session_v1_flush(gav1_ip_session_v1* s){
    if(!s)return GAV1_INVALID;
    if(s->failed)return GAV1_EXECUTION_FAILED;
    s->flushed=true;return GAV1_OK;
}
extern "C" void gav1_ip_session_v1_destroy(gav1_ip_session_v1* s){delete s;}
