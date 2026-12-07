#ifndef GAV1_RATE_H
#define GAV1_RATE_H
#include "gav1/coeff.h"
#ifdef __cplusplus
extern "C" {
#endif
enum {GAV1_RATE_FIELDS=12,GAV1_RATE_CONTEXTS=42,GAV1_RATE_TABLE_MAX=4096};
typedef struct gav1_rate_entry {uint16_t offset,count;} gav1_rate_entry;
typedef struct gav1_rate_profile {
    gav1_rate_entry entry[GAV1_RATE_FIELDS][GAV1_RATE_CONTEXTS];
    uint16_t widths[GAV1_RATE_TABLE_MAX];
    uint16_t width_count;
    uint8_t skip,sign,inter;
} gav1_rate_profile;
typedef struct gav1_coeff_cost_result {
    double bits;
    uint16_t symbols;
    uint8_t cul,dc;
} gav1_coeff_cost_result;
/* Exact binary64 compensated sum for the pinned Python 3.12 reference.
 * Input widths 1..32768, in original order. No reassociation/fast-math. */
GAV1_API gav1_status gav1_rate_sum(const uint16_t*,size_t,double*);
/* Typed contextual CDF-width profile supplied by the codec owner.
 * Returns only numeric cost and context; no external syntax-row output.
 * Profile creation and normative CDF selection remain caller contracts. */
GAV1_API gav1_status gav1_coeff_cost(const gav1_sparse_coeff*,const gav1_rate_profile*,gav1_coeff_cost_result*);
#ifdef __cplusplus
}
#endif
#endif
