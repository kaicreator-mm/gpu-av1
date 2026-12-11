#include "wide_ffmpeg.h"
#include <errno.h>
#include <stdlib.h>
#include <string.h>
#include <libavutil/error.h>
#include <libavutil/pixfmt.h>
#include <libavutil/mem.h>

enum { W=1920,H=1080,FRAME=W*H*3/2 };
struct r5_wide_ffmpeg {
    r5_wide_stream* stream;
    uint8_t* packed;
    int failed;
};
static int status(int code){
    switch(code){
    case R5_WIDE_OK:return 0;
    case R5_WIDE_AGAIN:return AVERROR(EAGAIN);
    case R5_WIDE_EOF:return AVERROR_EOF;
    case R5_WIDE_INVALID:return AVERROR(EINVAL);
    case R5_WIDE_NOMEM:return AVERROR(ENOMEM);
    default:return AVERROR_EXTERNAL;
    }
}
int r5_wide_ffmpeg_create(const r5_wide_config* cfg,r5_wide_ffmpeg** out){
    if(!out||*out)return AVERROR(EINVAL);
    r5_wide_ffmpeg* s=av_mallocz(sizeof(*s));
    if(!s)return AVERROR(ENOMEM);
    int rc=status(r5_wide_stream_create(cfg,&s->stream));
    if(rc<0){av_free(s);return rc;}
    s->packed=av_malloc(FRAME);
    if(!s->packed){r5_wide_stream_destroy(s->stream);av_free(s);return AVERROR(ENOMEM);}
    *out=s;return 0;
}
int r5_wide_ffmpeg_send_frame(r5_wide_ffmpeg* s,const AVFrame* f){
    if(!s)return AVERROR(EINVAL);
    if(s->failed)return AVERROR_EXTERNAL;
    if(!f)return status(r5_wide_stream_flush(s->stream));
    if(f->format!=AV_PIX_FMT_YUV420P||f->width!=W||f->height!=H||
       f->time_base.num!=1||f->time_base.den!=30||f->pts<0||
       f->crop_top||f->crop_bottom||f->crop_left||f->crop_right)return AVERROR(EINVAL);
    size_t pos=0;
    for(int p=0;p<3;++p){
        int w=p?W/2:W,h=p?H/2:H;
        if(!f->data[p]||f->linesize[p]<w)return AVERROR(EINVAL);
        for(int y=0;y<h;++y){
            memcpy(s->packed+pos,f->data[p]+(size_t)y*f->linesize[p],w);pos+=w;
        }
    }
    return status(r5_wide_stream_submit(s->stream,s->packed,pos,f->pts));
}
int r5_wide_ffmpeg_receive_packet(r5_wide_ffmpeg* s,AVPacket* out){
    if(!s||!out||out->buf||out->data||out->side_data||out->opaque_ref)return AVERROR(EINVAL);
    if(s->failed)return AVERROR_EXTERNAL;
    r5_wide_packet* p=NULL;
    int rc=status(r5_wide_stream_receive(s->stream,&p));
    if(rc<0)return rc;
    r5_wide_packet_view v;
    rc=status(r5_wide_packet_get_view(p,&v));
    if(rc>=0){
        rc=av_new_packet(out,(int)v.size);
        if(rc>=0){
            memcpy(out->data,v.data,v.size);
            out->pts=v.pts;out->dts=v.dts;out->duration=v.duration;
            out->time_base=(AVRational){1,30};out->flags=v.key?AV_PKT_FLAG_KEY:0;
        }
    }
    r5_wide_packet_destroy(p);
    if(rc<0){av_packet_unref(out);s->failed=1;}
    return rc;
}
void r5_wide_ffmpeg_destroy(r5_wide_ffmpeg* s){
    if(!s)return;
    r5_wide_stream_destroy(s->stream);av_free(s->packed);av_free(s);
}
