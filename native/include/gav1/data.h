#ifndef GAV1_DATA_H
#define GAV1_DATA_H
#include <stddef.h>
#include <stdint.h>
#ifdef __cplusplus
extern "C" {
#endif
#if defined(__GNUC__)
#define GAV1_API __attribute__((visibility("default")))
#else
#define GAV1_API
#endif
typedef enum gav1_status {
    GAV1_OK=0, GAV1_INVALID=1, GAV1_UNSUPPORTED=2, GAV1_NO_MEMORY=3,
    GAV1_AGAIN=4, GAV1_EOF=5, GAV1_EXECUTION_FAILED=6
} gav1_status;
typedef struct gav1_sparse_coeff {
    uint16_t tx_size;
    uint16_t eob;
    int16_t scan[16];
} gav1_sparse_coeff;
typedef struct gav1_frame gav1_frame;
typedef struct gav1_frame_view {
    uint32_t visible_width, visible_height, padded_width, padded_height;
    uint64_t epoch;
    const uint8_t *plane[3];
    size_t stride[3], bytes[3];
} gav1_frame_view;
/* Version 1 bounded data ABI, not yet an encoder API. */
GAV1_API uint32_t gav1_data_abi_version(void);
/* YUV420, contiguous visible input. Owns a copy; edge-extends bottom rows.
 * On error *out is unchanged. Caller initializes out to NULL.
 * View pointers are read-only and valid until frame_destroy. */
GAV1_API gav1_status gav1_frame_create(uint32_t width,uint32_t height,uint64_t epoch,
    const uint8_t *input,size_t length,gav1_frame **out);
GAV1_API gav1_status gav1_frame_get_view(const gav1_frame *frame,gav1_frame_view *out);
GAV1_API void gav1_frame_destroy(gav1_frame *frame);
/* Bounded prefix of the current reference search, not arbitrary AV1 coeffs.
 * Dense length min(tx_size,32)^2. Strict canonical EOB and magnitude caps.
 * On error output unchanged. */
GAV1_API gav1_status gav1_coeff_pack(uint16_t tx_size,const int32_t *dense,size_t length,gav1_sparse_coeff *out);
GAV1_API gav1_status gav1_coeff_unpack(const gav1_sparse_coeff *coeff,int32_t *dense,size_t length);
#ifdef __cplusplus
}
#endif
#endif
