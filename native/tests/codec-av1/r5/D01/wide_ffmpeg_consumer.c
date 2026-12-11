#include "wide_ffmpeg.h"
#include <libavformat/avformat.h>
#include <libavutil/error.h>
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(x) do { if(!(x)){fprintf(stderr,"FAIL line %d: %s\n",__LINE__,#x);return 1;} } while(0)
typedef struct { AVPacket* pk[4]; unsigned calls; int fail_second; } fixture;
static int encode(void* opaque,const uint8_t* raw,size_t len,uint32_t n,uint64_t first,r5_wide_emit emit,void* ctx){
    fixture* f=opaque;
    if(n!=4||len!=4u*1920*1080*3/2||first!=4*f->calls||raw[0]!=41||raw[1920*1080]!=240||raw[1920*1080*5/4]!=110)return R5_WIDE_FAILED;
    ++f->calls;
    for(unsigned i=0;i<n;++i){
        if(emit(ctx,f->pk[i]->data,f->pk[i]->size,i,i==0))return R5_WIDE_FAILED;
    }
    return f->fail_second&&first?R5_WIDE_FAILED:R5_WIDE_OK;
}
int main(int argc,char** argv){
    CHECK(argc==3);
    AVFormatContext* in=NULL;
    CHECK(avformat_open_input(&in,argv[1],NULL,NULL)>=0);
    CHECK(avformat_find_stream_info(in,NULL)>=0&&in->nb_streams==1);
    fixture f={0};
    for(int i=0;i<4;++i){f.pk[i]=av_packet_alloc();CHECK(f.pk[i]&&av_read_frame(in,f.pk[i])>=0);}
    AVFormatContext* mux=NULL;
    CHECK(avformat_alloc_output_context2(&mux,NULL,"ivf",argv[2])>=0&&mux);
    AVStream* st=avformat_new_stream(mux,NULL);CHECK(st);
    CHECK(avcodec_parameters_copy(st->codecpar,in->streams[0]->codecpar)>=0);
    st->time_base=(AVRational){1,30};st->avg_frame_rate=(AVRational){30,1};
    CHECK(avio_open(&mux->pb,argv[2],AVIO_FLAG_WRITE)>=0&&avformat_write_header(mux,NULL)>=0);
    AVFrame* frame=av_frame_alloc();AVPacket* out=av_packet_alloc();CHECK(frame&&out);
    frame->format=AV_PIX_FMT_YUV420P;frame->width=1920;frame->height=1080;frame->time_base=(AVRational){1,30};
    CHECK(av_frame_get_buffer(frame,128)>=0&&frame->linesize[0]>=1920);
    for(int p=0;p<3;++p)for(int y=0;y<(p?540:1080);++y)memset(frame->data[p]+y*frame->linesize[p],p==0?41:p==1?240:110,p?960:1920);
    r5_wide_config cfg={sizeof(cfg),8,encode,&f};r5_wide_ffmpeg* s=NULL;
    CHECK(r5_wide_ffmpeg_create(&cfg,&s)==0);
    CHECK(r5_wide_ffmpeg_receive_packet(s,out)==AVERROR(EAGAIN));
    CHECK(r5_wide_ffmpeg_send_frame(s,NULL)==AVERROR(EINVAL));
    frame->pts=0;frame->time_base.den=25;CHECK(r5_wide_ffmpeg_send_frame(s,frame)==AVERROR(EINVAL));frame->time_base.den=30;
    unsigned count=0;
    for(int i=0;i<8;++i){
        frame->pts=i;CHECK(r5_wide_ffmpeg_send_frame(s,frame)==0);
        if(i==3){frame->pts=4;CHECK(r5_wide_ffmpeg_send_frame(s,frame)==AVERROR(EAGAIN));}
        if(i%4!=3)continue;
        for(int j=0;j<4;++j){
            CHECK(r5_wide_ffmpeg_receive_packet(s,out)==0);
            CHECK(out->pts==count&&out->dts==count&&out->duration==1&&out->time_base.den==30);
            CHECK(!!(out->flags&AV_PKT_FLAG_KEY)==(j==0));
            CHECK(out->size==f.pk[j]->size&&!memcmp(out->data,f.pk[j]->data,out->size));
            out->stream_index=st->index;av_packet_rescale_ts(out,out->time_base,st->time_base);
            CHECK(av_interleaved_write_frame(mux,out)>=0);av_packet_unref(out);++count;
        }
        CHECK(r5_wide_ffmpeg_receive_packet(s,out)==AVERROR(EAGAIN));
    }
    CHECK(r5_wide_ffmpeg_send_frame(s,NULL)==0&&r5_wide_ffmpeg_receive_packet(s,out)==AVERROR_EOF);
    CHECK(count==8&&f.calls==2&&av_write_trailer(mux)>=0);
    r5_wide_ffmpeg_destroy(s);s=NULL;f.calls=0;f.fail_second=1;
    CHECK(r5_wide_ffmpeg_create(&cfg,&s)==0);
    for(int i=0;i<8;++i){
        frame->pts=i;
        int rc=r5_wide_ffmpeg_send_frame(s,frame);
        if(i==7){CHECK(rc==AVERROR_EXTERNAL&&r5_wide_ffmpeg_receive_packet(s,out)==AVERROR_EXTERNAL&&!out->data);break;}
        CHECK(rc==0);
        if(i==3)for(int j=0;j<4;++j){CHECK(r5_wide_ffmpeg_receive_packet(s,out)==0);av_packet_unref(out);}
    }
    r5_wide_ffmpeg_destroy(s);
    av_packet_free(&out);av_frame_free(&frame);for(int i=0;i<4;++i)av_packet_free(&f.pk[i]);
    avformat_close_input(&in);avio_closep(&mux->pb);avformat_free_context(mux);
    puts("PASS public FFmpeg AVFrame/AVPacket, IVF mux, backpressure, failed GOP atomicity");
    return 0;
}
