#pragma once
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
// Versioned borrowed native TXB view. No retention, no GPU dispatch.
// Return 0 success; 1 unsupported without writes; negative hard error.
typedef struct {
 uint32_t n,eob,tx_size,tx_type,plane,is_inter,fast,use_sharpness,delta_q_present,picture_qp,lambda;
 int32_t txb_skip_context,dc_sign_context;
 uint32_t sq_size,early_exit_th,qindex,has_iq,shift;
} R9TxbV1;
uint32_t r9_rdoq_abi_version(void);
int r9_rdoq_v1(const R9TxbV1*,const int32_t*,int32_t*,int32_t*,uint16_t*,const int16_t*,const int16_t*,const void*,uint32_t,const void*,uint32_t);
#ifdef __cplusplus
}
#endif
