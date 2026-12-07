#ifndef GAV1_KEY_PROFILE_H
#define GAV1_KEY_PROFILE_H
#include "gav1/context.h"
#include "gav1/rate.h"
#ifdef __cplusplus
extern "C" {
#endif
/* Immutable Q208 key-frame coefficient profile selected from actual
 * neighboring contexts. A root luma TX is 32/64; chroma 16/32;
 * split_luma is a TX32 inside an intra64 split. Counts 1 or 2.
 * weights are visible 4x4 counts, or NULL for uniform weighting.
 * Returned pointer is process-lifetime read-only; no per-TX copying. */
GAV1_API gav1_status gav1_key_profile(uint16_t tx,uint8_t plane,uint8_t split_luma,
    const gav1_coeff_context *above,const gav1_coeff_context *left,size_t count,
    const uint8_t *weights,const gav1_rate_profile **out);
/* P luma uses a 16-pixel grid (count tx/16), chroma retains
 * key profile counts. split indicates luma child TX32/TX16. */
GAV1_API gav1_status gav1_inter_profile(uint16_t tx,uint8_t plane,uint8_t split,
    const gav1_coeff_context *above,const gav1_coeff_context *left,size_t count,
    const uint8_t *weights,const gav1_rate_profile **out);
#ifdef __cplusplus
}
#endif
#endif
