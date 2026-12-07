#ifndef GAV1_ENCODER_H
#define GAV1_ENCODER_H
#include "gav1/data.h"
#ifdef __cplusplus
extern "C" {
#endif
/* P01 public boundary, not a working encoder session yet. P02 supplies
 * the actual codec implementation; no fabricated packets on this path. */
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
#ifdef __cplusplus
}
#endif
#endif
