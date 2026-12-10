#pragma once
#include <cstdint>
#include <cstddef>
// C ABI for bounded independent prediction scoring. All buffers caller-owned.
// candidates are contiguous Y,U,V 4:2:0 blocks, zero candidate first.
// returns number of retained indices or -1; no output on rejection.
extern "C" int r5_mode_rank(unsigned size,unsigned count,unsigned k,
 const uint8_t* source,size_t source_bytes,const uint8_t* predictions,size_t prediction_bytes,
 const int32_t* vectors,size_t vector_count,uint32_t* scores,size_t score_count,
 uint32_t* indices,size_t index_count) noexcept;
