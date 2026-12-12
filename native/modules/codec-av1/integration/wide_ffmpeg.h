#ifndef GAV1_WIDE_FFMPEG_H
#define GAV1_WIDE_FFMPEG_H
#include "wide_stream_abi.h"
#ifdef __cplusplus
extern "C" {
#endif
#include <libavutil/frame.h>
#include <libavcodec/packet.h>
/* Public libav* consumer, not registered as a libavcodec FFCodec.
 * Caller provides the already admitted provider; one owner thread.
 * Input: visible 1080p YUV420P, time_base 1/30, PTS 0..frames-1.
 * Output: owned AVPacket with 1/30 timestamps, duration 1.
 * NULL frame means flush; EAGAIN means drain and retry same frame.
 * Caller must validate complete stream before final publication.
 */
typedef struct r5_wide_ffmpeg r5_wide_ffmpeg;
int r5_wide_ffmpeg_create(const r5_wide_config*,r5_wide_ffmpeg**);
int r5_wide_ffmpeg_send_frame(r5_wide_ffmpeg*,const AVFrame*);
int r5_wide_ffmpeg_receive_packet(r5_wide_ffmpeg*,AVPacket*);
void r5_wide_ffmpeg_destroy(r5_wide_ffmpeg*);
#ifdef __cplusplus
}
#endif
#endif
