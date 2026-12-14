/* A01: exercise the upstream 2.3.0 public API, not a replacement encoder. */
#include <EbSvtAv1Enc.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define W 1920u
#define H 1080u
#define N 12u
static void check(EbErrorType rc, const char *op) {
    if (rc != EB_ErrorNone) { fprintf(stderr, "%s: 0x%x\n", op, (unsigned)rc); exit(1); }
}
static void le(FILE *f, uint64_t v, unsigned n) {
    for (unsigned i=0; i<n; ++i) if (fputc((int)((v>>(8*i))&255),f)==EOF) exit(2);
}
static void put(FILE *f,const void *p,size_t n) { if(fwrite(p,1,n,f)!=n) exit(2); }
int main(int argc,char **argv) {
    if(argc!=2) { fprintf(stderr,"usage: %s output.ivf\n",argv[0]); return 2; }
    const char *version=svt_av1_get_version();
    if(strncmp(version,"v2.3.0",6) && strncmp(version,"2.3.0",5)) { fprintf(stderr,"unexpected SVT version: %s\n",version); return 2; }
    FILE *f=fopen(argv[1],"wbx"); if(!f) { perror("output"); return 2; }
    put(f,"DKIF",4);le(f,0,2);le(f,32,2);put(f,"AV01",4);le(f,W,2);le(f,H,2);le(f,30,4);le(f,1,4);le(f,0,4);le(f,0,4);
    EbComponentType *enc=NULL; EbSvtAv1EncConfiguration cfg;
    check(svt_av1_enc_init_handle(&enc,NULL,&cfg),"handle");
    cfg.source_width=W;cfg.source_height=H;cfg.frame_rate_numerator=30;cfg.frame_rate_denominator=1;
    cfg.encoder_bit_depth=8;cfg.encoder_color_format=EB_YUV420;cfg.enc_mode=10;cfg.rate_control_mode=0;cfg.qp=36;
    check(svt_av1_enc_parse_parameter(&cfg,"lp","2"),"lp");
    check(svt_av1_enc_set_parameter(enc,&cfg),"config");check(svt_av1_enc_init(enc),"init");
    size_t ysize=(size_t)W*H, bytes=ysize*3/2;
    uint8_t *pixels=malloc(bytes);if(!pixels)return 2;
    EbSvtIOFormat io={0};io.luma=pixels;io.cb=pixels+ysize;io.cr=pixels+ysize+ysize/4;io.y_stride=W;io.cb_stride=io.cr_stride=W/2;io.width=W;io.height=H;io.color_fmt=EB_YUV420;io.bit_depth=EB_EIGHT_BIT;
    EbBufferHeaderType in={0};in.size=sizeof(in);in.p_buffer=(uint8_t*)&io;in.n_alloc_len=in.n_filled_len=(uint32_t)bytes;in.pic_type=EB_AV1_INVALID_PICTURE;
    for(unsigned j=0;j<N;++j) {
        for(unsigned y=0;y<H;++y)for(unsigned x=0;x<W;++x)io.luma[(size_t)y*W+x]=(uint8_t)(x/4+y/3+((x+16*j)/64%2)*70+j*3);
        memset(io.cb,96+j,ysize/4);memset(io.cr,160-j,ysize/4);in.pts=j;
        check(svt_av1_enc_send_picture(enc,&in),"send");
    }
    EbBufferHeaderType eos={0};eos.size=sizeof(eos);eos.flags=EB_BUFFERFLAG_EOS;check(svt_av1_enc_send_picture(enc,&eos),"eos");
    unsigned packets=0;uint64_t payload=0;int done=0;
    while(!done) {
        EbBufferHeaderType *out=NULL;check(svt_av1_enc_get_packet(enc,&out,1),"receive");
        if(!out || (out->flags&EB_BUFFERFLAG_ERROR_MASK))return 3;
        done=(out->flags&EB_BUFFERFLAG_EOS)!=0;
        if(out->n_filled_len){le(f,out->n_filled_len,4);le(f,packets,8);put(f,out->p_buffer,out->n_filled_len);++packets;payload+=out->n_filled_len;}
        svt_av1_enc_release_out_buffer(&out);
    }
    check(svt_av1_enc_deinit(enc),"deinit");check(svt_av1_enc_deinit_handle(enc),"deinit_handle");free(pixels);
    if(!packets||fseek(f,24,SEEK_SET)!=0)return 2;
    le(f,packets,4);if(fclose(f)!=0)return 2;
    printf("SVT_API_SMOKE version=%s frames_in=%u packets=%u payload=%llu eos=1\n",version,N,packets,(unsigned long long)payload);
    return 0;
}
