#ifndef GAV1_ENTROPY_H
#define GAV1_ENTROPY_H
#include "gav1/data.h"
#ifdef __cplusplus
extern "C" {
#endif
typedef struct gav1_symbol {uint32_t offset;uint16_t alphabet,symbol;} gav1_symbol;
typedef struct gav1_entropy_state {uint32_t loaded_bits;uint16_t range,replay_value;uint8_t renorm;} gav1_entropy_state;
/* Writes raw tile payload and per-symbol arithmetic state, not OBU framing.
 * CDF values are increasing, terminal 32768. Caller supplies nonaliasing
 * buffers, state capacity >= count, payload capacity >= ceil((15+13*count)/8).
 * Output unchanged on error. Bounded reference-compatible arithmetic path. */
GAV1_API gav1_status gav1_entropy_encode(const gav1_symbol *symbols,size_t count,const uint16_t *cdf,size_t cdf_count,uint8_t *payload,size_t cap,size_t *written,gav1_entropy_state *states);
#ifdef __cplusplus
}
#endif
#endif
