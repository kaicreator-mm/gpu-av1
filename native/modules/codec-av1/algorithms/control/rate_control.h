#ifndef GAV1_R5_CONTROL_H
#define GAV1_R5_CONTROL_H
#include "gav1/data.h"
#ifdef __cplusplus
extern "C" {
#endif
/* Scoped 30fps, Q128..240 step16. One coding owner, one pending picture.
 * Complexity is an encoder-side positive relative index (1..1024).
 * Buffer is a virtual bit queue, not a claim of AV1 decoder-model conformance.
 * Actual payload bits only; rejected trials never advance the committed clock. */
typedef struct gav1_r5_rate gav1_r5_rate;
typedef struct gav1_r5_rate_config {uint32_t struct_size,target_bps,buffer_bits,initial_fullness,initial_qindex;} gav1_r5_rate_config;
typedef struct gav1_r5_plan {uint64_t token;uint32_t qindex,budget_bits,room_bits,trial;} gav1_r5_plan;
typedef struct gav1_r5_decision {uint64_t token;uint32_t qindex,bits,trial_count;} gav1_r5_decision;
typedef struct gav1_r5_rate_state {uint64_t frames,bits,drained_bits,underflow_bits;uint32_t fullness,qindex,complexity,pending;} gav1_r5_rate_state;
GAV1_API gav1_status gav1_r5_rate_create(const gav1_r5_rate_config*,gav1_r5_rate**);
GAV1_API void gav1_r5_rate_destroy(gav1_r5_rate*);
GAV1_API gav1_status gav1_r5_rate_get(const gav1_r5_rate*,gav1_r5_rate_state*);
GAV1_API gav1_status gav1_r5_rate_begin(gav1_r5_rate*,uint32_t complexity,gav1_r5_plan*);
/* AGAIN: next distinct trial; OK: decision ready; EXECUTION_FAILED: no feasible
 * observed packet, abort required. Caller retains actual packets separately.
 * On INVALID no mutation. Commit only exact selected trial after packet admission. */
GAV1_API gav1_status gav1_r5_rate_observe(gav1_r5_rate*,uint64_t token,uint32_t qindex,uint32_t bits,gav1_r5_plan*,gav1_r5_decision*);
GAV1_API gav1_status gav1_r5_rate_commit(gav1_r5_rate*,const gav1_r5_decision*);
GAV1_API gav1_status gav1_r5_rate_abort(gav1_r5_rate*,uint64_t token);
/* Evidence for the current completed trial sequence, before commit/abort.
 * Boundary flags are observations, not proof that every other Q is infeasible. */
enum {GAV1_R5_RATE_WITHIN_TOLERANCE=1,GAV1_R5_RATE_Q_FLOOR_LOW=2,GAV1_R5_RATE_Q_CEILING_HIGH=4,GAV1_R5_RATE_TRIAL_LIMIT=8,GAV1_R5_RATE_NO_FEASIBLE=16};
typedef struct gav1_r5_rate_feedback {uint32_t budget_bits,room_bits,observed_min_bits,observed_max_bits,flags,trial_count;} gav1_r5_rate_feedback;
GAV1_API gav1_status gav1_r5_rate_get_feedback(const gav1_r5_rate*,gav1_r5_rate_feedback*);
#ifdef __cplusplus
}
#endif
#endif
