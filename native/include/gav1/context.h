#ifndef GAV1_CONTEXT_H
#define GAV1_CONTEXT_H
#include "gav1/data.h"
#ifdef __cplusplus
extern "C" {
#endif
typedef struct gav1_coeff_context {uint8_t cul_level,dc_category;} gav1_coeff_context;
typedef struct gav1_tx_context {uint8_t size;gav1_coeff_context coeff;} gav1_tx_context;
typedef struct gav1_context_cell {
    uint8_t present,partition_size,skip;
    int16_t mv_y,mv_x;
    gav1_coeff_context plane[3];
    gav1_tx_context luma[4];
} gav1_context_cell;
typedef struct gav1_context_grid gav1_context_grid;
/* 32-luma cell grid with 4 16-luma TX contexts per cell. All cells of
 * one SB are committed atomically in raster order; trial state remains
 * private to the caller. Outside-frame/uncommitted read returns empty. */
GAV1_API gav1_status gav1_context_create(uint32_t padded_width,uint32_t padded_height,gav1_context_grid **out);
GAV1_API gav1_status gav1_context_get(const gav1_context_grid *,int32_t x,int32_t y,gav1_context_cell *out);
GAV1_API gav1_status gav1_context_commit_sb(gav1_context_grid *,uint32_t sb,const gav1_context_cell cells[4]);
GAV1_API uint32_t gav1_context_committed(const gav1_context_grid *);
GAV1_API void gav1_context_destroy(gav1_context_grid *);
#ifdef __cplusplus
}
#endif
#endif
