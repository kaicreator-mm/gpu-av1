#pragma once
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
// Synchronous borrowed native-owner view. No device allocation, no retained pointers.
// 0=success, 1=unsupported (no writes), negative=hard error. ABI v1.
typedef struct {
 const uint8_t *src,*ref;
 uint32_t ss,rs,raw,bw,bh,sw,sh,skip;
 int32_t initial_x,initial_y;
} R9HmeV1;
typedef struct {uint32_t sad;int32_t x,y;} R9HmeOutV1;
typedef struct {
 const uint8_t *src,*ref;
 uint32_t ss,rs,sw,sh,sub;
 int32_t ox,oy;
} R9FullpelV1;
typedef struct {uint32_t sad,mv;} R9BestV1;
uint32_t r9_me_abi_version(void);
int r9_me_hme_v1(const R9HmeV1*,R9HmeOutV1*);
// Optional owner-declared HME group, 1..16 entries; per-item status.
int r9_me_hme_batch_v1(const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*);
int r9_me_fullpel_v1(const R9FullpelV1*,const R9BestV1*,R9BestV1*);
#ifdef __cplusplus
}
#endif
