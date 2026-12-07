#include "gav1/data.h"
#include "gav1/encoder.h"
#include <stdlib.h>
#include <string.h>
#define CHECK(x) do {if(!(x))return __LINE__;} while(0)
int main(void){
    CHECK(gav1_data_abi_version()==1);
    size_t len=640*384*3/2;
    uint8_t *input=malloc(len);CHECK(input);
    memset(input,23,len);
    gav1_frame *f=NULL;
    CHECK(gav1_frame_create(640,384,7,input,len,&f)==GAV1_OK);
    memset(input,0,len);free(input);
    gav1_frame_view v;
    CHECK(gav1_frame_get_view(f,&v)==GAV1_OK);
    CHECK(v.epoch==7&&v.padded_height==384&&v.stride[1]==320&&v.plane[2][0]==23);
    gav1_frame_destroy(f);
    f=NULL;uint8_t x=0;
    CHECK(gav1_frame_create(1,1,0,&x,1,&f)==GAV1_UNSUPPORTED&&f==NULL);
    int32_t a[256]={0},b[256]={0};gav1_sparse_coeff c;
    a[0]=-1023;a[16]=63;
    CHECK(gav1_coeff_pack(16,a,256,&c)==GAV1_OK&&c.eob==3);
    CHECK(gav1_coeff_unpack(&c,b,256)==GAV1_OK&&!memcmp(a,b,sizeof a));
    a[255]=1;CHECK(gav1_coeff_pack(16,a,256,&c)==GAV1_INVALID);
    c.eob=2;CHECK(gav1_coeff_unpack(&c,b,256)==GAV1_INVALID);
    gav1_encoder_config cfg={sizeof cfg,1920,1080,30,1,3,208,1};
    CHECK(gav1_encoder_config_validate(&cfg)==GAV1_OK);
    cfg.qindex=224;CHECK(gav1_encoder_config_validate(&cfg)==GAV1_UNSUPPORTED);
    gav1_packet *packet=NULL;uint8_t payload[2]={3,5};gav1_packet_view pv;
    CHECK(gav1_packet_create(payload,2,0,0,1,1,&packet)==GAV1_OK);
    payload[0]=0;CHECK(gav1_packet_get_view(packet,&pv)==GAV1_OK&&pv.data[0]==3&&pv.size==2&&pv.key==1);
    gav1_packet_destroy(packet);
    return 0;
}
