#ifndef GAV1_WIDE_STREAM_ABI_H
#define GAV1_WIDE_STREAM_ABI_H
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
/* Separate experimental ABI: one externally admitted synchronous provider,
 * 1080p YUV420p/30, Q208, 2..4-frame closed GOPs. Does not own GPU leases.
 * All calls are on one owner thread. Callback may emit only during encode.
 * Callback buffers are borrowed during emit; session owns independent copies.
 * Successful group commit publishes all packets, never partial group output.
 * A later failed group does not revoke packets already returned to caller.
 */
enum { R5_WIDE_OK=0, R5_WIDE_INVALID=1, R5_WIDE_AGAIN=4, R5_WIDE_EOF=5,
       R5_WIDE_FAILED=6, R5_WIDE_NOMEM=3 };
typedef struct r5_wide_stream r5_wide_stream;
typedef struct r5_wide_packet r5_wide_packet;
typedef int (*r5_wide_emit)(void*,const uint8_t*,size_t,uint32_t,uint32_t);
typedef int (*r5_wide_encode)(void*,const uint8_t*,size_t,uint32_t,uint64_t,r5_wide_emit,void*);
typedef struct {
    uint32_t struct_size,frames;
    r5_wide_encode encode;
    void* opaque;
} r5_wide_config;
typedef struct {
    const uint8_t* data;
    size_t size;
    int64_t pts,dts;
    uint32_t duration,key;
} r5_wide_packet_view;
uint32_t r5_wide_stream_abi(void);
int r5_wide_stream_create(const r5_wide_config*,r5_wide_stream**);
int r5_wide_stream_submit(r5_wide_stream*,const uint8_t*,size_t,int64_t);
int r5_wide_stream_receive(r5_wide_stream*,r5_wide_packet**);
int r5_wide_stream_flush(r5_wide_stream*);
void r5_wide_stream_destroy(r5_wide_stream*);
int r5_wide_packet_get_view(const r5_wide_packet*,r5_wide_packet_view*);
void r5_wide_packet_destroy(r5_wide_packet*);
#ifdef __cplusplus
}
#endif
#endif
