#ifndef GAV1_SCORE_H
#define GAV1_SCORE_H
#include "gav1/data.h"
#ifdef __cplusplus
extern "C" {
#endif
typedef struct gav1_score_pool gav1_score_pool;
typedef struct gav1_score_group {
    uint32_t count,qindex;
    const uint8_t *source,*prediction;
    size_t pixels;
    gav1_sparse_coeff coeff[2];
} gav1_score_group;
typedef struct gav1_score_result {
    int32_t error;
    uint32_t pixels;
    uint64_t sse;
    uint8_t recon[4096];
} gav1_score_result;
typedef struct gav1_score_stats {
    uint64_t waves,groups,candidates,input_payload_bytes,result_payload_bytes,early_groups,reordered_waves;
    uint32_t peak_in_flight;
} gav1_score_stats;
/* Scoped CPU provider: at most twelve groups/two AC candidates per group,
 * one live wave. Caller validates causal independence and exact identity. The caller pins the algorithm library digest. Copies
 * immutable inputs on submit; workers retain no caller pointers.
 * Consume in group order; last consume drains the wave. On fault the
 * pool is poisoned; caller must discard incomplete codec publication.
 * All calls from a single owner, destroy joins outstanding work. */
GAV1_API gav1_status gav1_score_create(const char *algorithm,const int *cpus,size_t workers,gav1_score_pool **out);
GAV1_API gav1_status gav1_score_submit(gav1_score_pool *,const gav1_score_group *,size_t groups,uint64_t *ticket);
GAV1_API gav1_status gav1_score_consume(gav1_score_pool *,uint64_t ticket,size_t group,gav1_score_result *out,size_t capacity);
GAV1_API gav1_status gav1_score_get_stats(gav1_score_pool *,gav1_score_stats *);
GAV1_API void gav1_score_destroy(gav1_score_pool *);
#ifdef __cplusplus
}
#endif
#endif
