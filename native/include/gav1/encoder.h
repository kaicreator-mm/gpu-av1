#ifndef GAV1_ENCODER_H
#define GAV1_ENCODER_H
#include "gav1/data.h"
#ifdef __cplusplus
extern "C" {
#endif
/* Common configuration/packet ABI. HW-R4 provides a scoped key-only
 * session; generic closed-GOP I/P Session is still a separate admission. */
typedef struct gav1_encoder_config {
    uint32_t struct_size,width,height,fps_num,fps_den,gop,qindex;
    uint32_t strategy; /* 1 = current coarse-error + sse-best research strategy */
} gav1_encoder_config;
typedef struct gav1_packet gav1_packet;
typedef struct gav1_packet_view {
    const uint8_t *data;
    size_t size;
    int64_t pts,dts;
    uint32_t duration,key;
} gav1_packet_view;
GAV1_API gav1_status gav1_encoder_config_validate(const gav1_encoder_config *);
GAV1_API gav1_status gav1_packet_create(const uint8_t *data,size_t size,int64_t pts,int64_t dts,uint32_t duration,uint32_t key,gav1_packet **out);
GAV1_API gav1_status gav1_packet_get_view(const gav1_packet *,gav1_packet_view *);
GAV1_API void gav1_packet_destroy(gav1_packet *);
/* Initial N02 vertical slice. Explicit gop=1, exactly one key frame per
 * session, Q208 strategy1, 30fps, 640x384 or 1920x1080. Linked native
 * algorithm library path must identify the qualified local backend.
 * Single owner, synchronous submit, copied owned packet, no Python.
 * No frame or packet is published on execution failure. Receive returns
 * AGAIN until packet ready, EOF after flush and all packets received.
 * Unsupported I/P configurations rejected; no silent key-frame substitution. */
typedef struct gav1_key_session gav1_key_session;
GAV1_API gav1_status gav1_key_session_create(const gav1_encoder_config *,const char *algorithm_library,gav1_key_session **out);
GAV1_API gav1_status gav1_key_session_submit(gav1_key_session *,const uint8_t *input,size_t length,int64_t pts);
GAV1_API gav1_status gav1_key_session_receive(gav1_key_session *,gav1_packet **out);
GAV1_API gav1_status gav1_key_session_flush(gav1_key_session *);
GAV1_API void gav1_key_session_destroy(gav1_key_session *);
#ifdef __cplusplus
}
#endif
#endif
