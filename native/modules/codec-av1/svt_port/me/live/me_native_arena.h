#pragma once
#include "me_native_abi.h"
// Synchronous native-owner borrow only. Identity is not a persistent lease.
// No allocation or reference may be retained after mapped group return.
typedef struct {
 const uint8_t* base;uint64_t bytes,picture;
 uintptr_t descriptor;
 uint32_t stride,width,height,scale,bit_depth,packed;
} R9ArenaV1;
typedef struct {
 R9ArenaV1 src,ref;
 uint64_t owner_picture;
 uint32_t segment,b64,list,reference;
} R9HmeArenaGroupV1;
#ifdef __cplusplus
extern "C" {
#endif
int r9_me_hme_mapped_v1(const R9HmeArenaGroupV1*,const R9HmeV1*,uint32_t,R9HmeOutV1*,int32_t*);
#ifdef __cplusplus
}
#endif
