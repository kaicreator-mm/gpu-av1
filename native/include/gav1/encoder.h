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
/* Additive native I/P session v1. FIXED_GLOBALMV is an explicit scoped
 * diagnostic strategy, INTEGER_SB64 is bounded integer motion with
 * SB64 prediction and adaptive luma TX. Closed GOPs start
 * with a key; subsequent P frames consume the previous committed
 * visible reconstruction. Single owner; no GPU or Python runtime.
 * Existing gav1_encoder_config_validate and key-only ABI are unchanged.
 * Submit returns AGAIN without consuming input while a packet is pending.
 * PTS strictly increases, nonnegative; no reordering (DTS=PTS).
 * Receive transfers packet ownership. Flush is idempotent; no new input
 * after flush. Execution failure poisons the session. No silent fallback.
 */
enum { GAV1_IP_V1_FIXED_GLOBALMV=1, GAV1_IP_V1_INTEGER_SB64=2 };
typedef struct gav1_ip_config_v1 {
    uint32_t struct_size,width,height,fps_num,fps_den,gop,qindex,profile;
} gav1_ip_config_v1;
typedef struct gav1_ip_session_v1 gav1_ip_session_v1;
GAV1_API gav1_status gav1_ip_session_v1_create(const gav1_ip_config_v1 *,const char *algorithm_library,gav1_ip_session_v1 **out);
GAV1_API gav1_status gav1_ip_session_v1_submit(gav1_ip_session_v1 *,const uint8_t *input,size_t length,int64_t pts);
GAV1_API gav1_status gav1_ip_session_v1_receive(gav1_ip_session_v1 *,gav1_packet **out);
/* Diagnostic borrowed view of the most recent successful reconstruction.
 * Valid until next successful submit or destruction; no view on failure.
 * Caller must copy before the next submit if retaining it. */
GAV1_API gav1_status gav1_ip_session_v1_recon(const gav1_ip_session_v1 *,const uint8_t **data,size_t *length);
GAV1_API gav1_status gav1_ip_session_v1_flush(gav1_ip_session_v1 *);
GAV1_API void gav1_ip_session_v1_destroy(gav1_ip_session_v1 *);

#ifdef __cplusplus
}
#endif
#endif
