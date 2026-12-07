#ifndef GAV1_COEFF_H
#define GAV1_COEFF_H
#include "gav1/data.h"
#ifdef __cplusplus
extern "C" {
#endif
/* Field numbers match the existing independent coefficient reference.
 * Fixed upper bound for the admitted 16-position coefficient prefix. */
enum {GAV1_COEFF_ROWS_MAX=512};
typedef struct gav1_coeff_row {int32_t field,symbol,context,ordinal,position,level;} gav1_coeff_row;
GAV1_API gav1_status gav1_coeff_plan(const gav1_sparse_coeff *,int skip,int signctx,int inter,
    gav1_coeff_row *rows,size_t capacity,size_t *written,uint8_t *cul,uint8_t *dc);
#ifdef __cplusplus
}
#endif
#endif
