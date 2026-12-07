#include "gav1/encoder.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#define CHECK(x) do{if(!(x)){fprintf(stderr,"line %d: %s\n",__LINE__,#x);return 1;}}while(0)
int main(int argc,char** argv){
    CHECK(argc==6);
    unsigned w=(unsigned)strtoul(argv[3],0,10),h=(unsigned)strtoul(argv[4],0,10);
    CHECK((w==640&&h==384)||(w==1920&&h==1080));
    size_t len=(size_t)w*h*3/2;uint8_t* buf=malloc(len);CHECK(buf);
    FILE* in=fopen(argv[2],"rb");CHECK(in);CHECK(fread(buf,1,len,in)==len);fclose(in);
    gav1_encoder_config cfg={sizeof cfg,w,h,30,1,2,208,1};
    gav1_key_session* s=0;gav1_packet* p=0;
    CHECK(gav1_key_session_create(&cfg,argv[1],&s)==GAV1_UNSUPPORTED&&!s);
    cfg.gop=1;CHECK(gav1_key_session_create(&cfg,argv[1],&s)==GAV1_OK&&s);
    CHECK(gav1_key_session_receive(s,&p)==GAV1_AGAIN&&!p);
    CHECK(gav1_key_session_submit(s,buf,len-1,0)==GAV1_INVALID);
    CHECK(gav1_key_session_submit(s,buf,len,7)==GAV1_OK);
    CHECK(gav1_key_session_submit(s,buf,len,8)==GAV1_INVALID);
    memset(buf,0,len);free(buf);
    CHECK(gav1_key_session_flush(s)==GAV1_OK);
    CHECK(gav1_key_session_receive(s,&p)==GAV1_OK&&p);
    CHECK(gav1_key_session_receive(s,&p)==GAV1_INVALID);
    gav1_packet* next=0;CHECK(gav1_key_session_receive(s,&next)==GAV1_EOF&&!next);
    gav1_key_session_destroy(s);s=0;
    // Packet ownership survives session destruction.
    gav1_packet_view v;CHECK(gav1_packet_get_view(p,&v)==GAV1_OK&&v.pts==7&&v.dts==7&&v.duration==1&&v.key==1);
    FILE* out=fopen(argv[5],"wb");CHECK(out);CHECK(fwrite(v.data,1,v.size,out)==v.size);CHECK(fclose(out)==0);
    gav1_packet_destroy(p);p=0;
    CHECK(gav1_key_session_create(&cfg,argv[1],&s)==GAV1_OK);
    CHECK(gav1_key_session_flush(s)==GAV1_OK&&gav1_key_session_receive(s,&p)==GAV1_EOF&&!p);
    gav1_key_session_destroy(s);s=0;
    CHECK(gav1_key_session_create(&cfg,"/nonexistent/gav1-algorithm.so",&s)==GAV1_OK);
    buf=calloc(len,1);CHECK(buf);CHECK(gav1_key_session_submit(s,buf,len,0)==GAV1_EXECUTION_FAILED);
    CHECK(gav1_key_session_receive(s,&p)==GAV1_EXECUTION_FAILED&&!p);
    CHECK(gav1_key_session_flush(s)==GAV1_EXECUTION_FAILED);
    CHECK(gav1_key_session_submit(s,buf,len,0)==GAV1_EXECUTION_FAILED);
    gav1_key_session_destroy(s);free(buf);
    puts("native key session actual packet/lifecycle PASS");return 0;
}
