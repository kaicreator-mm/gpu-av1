#include "gav1/encoder.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"line %d: %s\n",__LINE__,#x);return 1;}}while(0)
static int put(FILE* f,uint64_t x,unsigned n){for(unsigned i=0;i<n;i++)if(fputc((int)((x>>(8*i))&255),f)==EOF)return 0;return 1;}
int main(int argc,char** argv){
    CHECK(argc==8||argc==9);
    unsigned profile=argc==9?GAV1_IP_V1_INTEGER_SB64:GAV1_IP_V1_FIXED_GLOBALMV;
    unsigned w=strtoul(argv[3],0,10),h=strtoul(argv[4],0,10),frames=strtoul(argv[5],0,10),gop=strtoul(argv[6],0,10);
    CHECK(frames>=2&&frames<=8);
    size_t len=(size_t)w*h*3/2;
    uint8_t* buf=malloc(len);CHECK(buf);
    char path[4096];CHECK(snprintf(path,sizeof path,"%s.ivf",argv[7])>0);FILE* ivf=fopen(path,"wb");CHECK(ivf);
    CHECK(snprintf(path,sizeof path,"%s.yuv",argv[7])>0);FILE* yuv=fopen(path,"wb");CHECK(yuv);
    FILE* in=fopen(argv[2],"rb");CHECK(in);
    CHECK(fwrite("DKIF",1,4,ivf)==4&&put(ivf,0,2)&&put(ivf,32,2)&&fwrite("AV01",1,4,ivf)==4&&
          put(ivf,w,2)&&put(ivf,h,2)&&put(ivf,30,4)&&put(ivf,1,4)&&put(ivf,frames,4)&&put(ivf,0,4));
    gav1_ip_config_v1 c={sizeof c,w,h,30,1,gop,208,profile};
    gav1_ip_session_v1* s=0;gav1_packet* p=0;const uint8_t* recon=0;size_t rlen=0;
    c.profile=999;CHECK(gav1_ip_session_v1_create(&c,argv[1],&s)==GAV1_UNSUPPORTED&&!s);c.profile=profile;
    CHECK(gav1_ip_session_v1_create(&c,argv[1],&s)==GAV1_OK&&s);
    CHECK(gav1_ip_session_v1_receive(s,&p)==GAV1_AGAIN&&!p);
    CHECK(gav1_ip_session_v1_recon(s,&recon,&rlen)==GAV1_AGAIN&&!recon);
    for(unsigned i=0;i<frames;i++){
        CHECK(fread(buf,1,len,in)==len);
        CHECK(gav1_ip_session_v1_submit(s,buf,len-1,i)==GAV1_INVALID);
        CHECK(gav1_ip_session_v1_submit(s,buf,len,i)==GAV1_OK);
        CHECK(gav1_ip_session_v1_submit(s,buf,len,i)==GAV1_INVALID);
        CHECK(gav1_ip_session_v1_submit(s,buf,len,i+1)==GAV1_AGAIN);
        memset(buf,0,len); // synchronous ownership: input can be reused
        recon=0;CHECK(gav1_ip_session_v1_recon(s,&recon,&rlen)==GAV1_OK&&rlen==len);
        CHECK(fwrite(recon,1,rlen,yuv)==rlen);
        if(i==frames-1)CHECK(gav1_ip_session_v1_flush(s)==GAV1_OK);
        CHECK(gav1_ip_session_v1_receive(s,&p)==GAV1_OK&&p);
        gav1_packet_view v;CHECK(gav1_packet_get_view(p,&v)==GAV1_OK&&v.pts==i&&v.dts==i&&v.duration==1&&v.key==(i%gop==0));
        if(i==frames-1){
            gav1_packet* next=0;
            CHECK(gav1_ip_session_v1_receive(s,&next)==GAV1_EOF&&!next);
            CHECK(gav1_ip_session_v1_flush(s)==GAV1_OK);
            CHECK(gav1_ip_session_v1_submit(s,buf,len,i+1)==GAV1_INVALID);
            gav1_ip_session_v1_destroy(s);s=0; // independent packet lifetime
        }
        CHECK(put(ivf,v.size,4)&&put(ivf,v.pts,8)&&fwrite(v.data,1,v.size,ivf)==v.size);
        gav1_packet_destroy(p);p=0;
        if(s)CHECK(gav1_ip_session_v1_receive(s,&p)==GAV1_AGAIN&&!p);
    }
    CHECK(fclose(in)==0&&fclose(ivf)==0&&fclose(yuv)==0);
    CHECK(gav1_ip_session_v1_create(&c,argv[1],&s)==GAV1_OK);
    CHECK(gav1_ip_session_v1_flush(s)==GAV1_OK&&gav1_ip_session_v1_flush(s)==GAV1_OK);
    CHECK(gav1_ip_session_v1_receive(s,&p)==GAV1_EOF&&!p&&gav1_ip_session_v1_submit(s,buf,len,0)==GAV1_INVALID);
    gav1_ip_session_v1_destroy(s);s=0;
    CHECK(gav1_ip_session_v1_create(&c,"/nonexistent/gav1-algorithm.so",&s)==GAV1_OK);
    CHECK(gav1_ip_session_v1_submit(s,buf,len,0)==GAV1_EXECUTION_FAILED);
    recon=0;rlen=0;CHECK(gav1_ip_session_v1_recon(s,&recon,&rlen)==GAV1_EXECUTION_FAILED&&!recon&&!rlen);
    CHECK(gav1_ip_session_v1_receive(s,&p)==GAV1_EXECUTION_FAILED&&!p&&gav1_ip_session_v1_flush(s)==GAV1_EXECUTION_FAILED);
    gav1_ip_session_v1_destroy(s);free(buf);
    printf("{\"frames\":%u,\"gop\":%u,\"width\":%u,\"height\":%u,\"profile\":%u,\"lifecycle\":true}\n",frames,gop,w,h,profile);
    return 0;
}
