#pragma once
#include "rdoq_native_abi.h"
typedef struct {R9TxbV1 txb;uint32_t fp,eob_th,eob_fast_th,tx_pixels,update_context;} R9FuseJobV1;
typedef struct {int16_t zbin[2],round[2],quant[2],qshift[2],round_fp[2],quant_fp[2],dequant[2];} R9QuantV1;
typedef struct {uint32_t initial_eob,pre_rdoq_eob,perform_rdoq,eob,cul;} R9FuseOutV1;
#ifdef __cplusplus
extern "C" {
#endif
int r9_residual_device_v1(const R9FuseJobV1*,const R9QuantV1*,const int16_t*,uint32_t,uint32_t,uint32_t,int32_t*,int32_t*,int32_t*,const int16_t*,const void*,uint32_t,const void*,uint32_t,R9FuseOutV1*);
int r9_fused_device_v1(const R9FuseJobV1*,const R9QuantV1*,const int32_t*,int32_t*,int32_t*,const int16_t*,const void*,uint32_t,const void*,uint32_t,R9FuseOutV1*);
#ifdef __cplusplus
}
#endif
