#pragma once
#include "gav1/data.h"
#include <cstdint>
#include <array>
#include <functional>
#include <span>
#include <vector>
#include <utility>
namespace gav1 {
// Scoped real key-frame vertical slice. Algorithms from existing native
// library; no reference interpreter at execution. One visible YUV420 frame.
struct KeyOutput {
    std::vector<uint8_t> packet,visible_recon,tile;
    std::vector<uint8_t> proposals; // optional candidate admission identities
    std::vector<uint8_t> canonical; // selected syntax + SB trial decisions
    uint64_t candidates{},ac{},sb{};
    uint64_t declared_created{},declared_retired{},declared_peak_live{},declared_peak_payload{};
    uint64_t native_unique{},native_region_reused{},native_conditional_reused{};
    uint64_t prepared{},conditional{},reused{},runtime_jobs{},runtime_peak{},runtime_bytes{},registered_bytes{},peak_payload{};
};
KeyOutput encode_key(uint32_t w,uint32_t h,std::span<const uint8_t> input,const char* algorithm_library,bool diagnostics=true,bool retain_recon=false);
// Explicit fixed GLOBALMV diagnostic strategy (not full N03 motion search).
KeyOutput encode_global_p(uint32_t w,uint32_t h,std::span<const uint8_t> input,std::span<const uint8_t> previous_visible_recon,const char* algorithm_library,bool diagnostics=true,bool continuous=true);
 // Internal synchronous codec seam. The runner borrows work and immutable
 // frame extents for one sealed <=4-SB frontier; must not retain callbacks.
enum class InterStage:uint8_t {numeric,rd_context,intra_rd,entropy,packet,reconstruction,publication,prepare};
struct InterStageTask {
    uint64_t id,ordinal;
    InterStage stage;
    uint32_t items;
    std::function<void()> run;
    // Optional actual normative commit, after compute proof. Owner only.
    std::function<void()> commit{};
};
enum class CodecBuffer:uint8_t {
    visible_source,visible_reference,source_y,source_u,source_v,
    reference_y,reference_u,reference_v,staged_packet,staged_recon,
    committed_packet,committed_recon
};
using CodecBytes=std::span<const uint8_t>;
// Views and output slots are borrowed only within the synchronous frontier.
// writer==0 is an existing immutable input; otherwise output is initially
// empty and the actual named body fills it. No physical aliasing claim.
struct CodecBinding {
    CodecBuffer role;
    size_t bytes;
    uint64_t writer;
    CodecBytes input;
    const CodecBytes* output;
};
struct InterFrontier {
    std::array<size_t,3> source_bytes,reference_bytes;
    std::span<const InterStageTask> tasks;
    bool finalization{}; // frame owner has sealed all raster work
    std::span<const CodecBinding> bindings{};
    bool split_rd{}; // bounded P raster only
    // Optional grouped execution of all independent numeric nodes; sealed
    // callback must complete before any RD node. No change to RD ordering.
    std::function<void()> numeric_group{};
    // Independent intra source analysis, before any ordered RD body.
    std::function<void()> intra_prepare{};
};
using InterFrontierRunner=std::function<void(const InterFrontier&)>;
inline constexpr size_t inverse_input_ints=5123,inverse_output_ints=9218;
inline constexpr unsigned inverse_batch_limit=70;
inline constexpr unsigned inverse_group_limit=4*inverse_batch_limit;
// Synchronous sealed mandatory-inter inverse batch. Each input/output is
// the existing exact native inverse wire. Provider must fill all results
// or throw; no CPU fallback. Not callable inside another physical ledger.
struct InverseRegion {unsigned plane,x,y,size;};
using InverseBatchExecutor=std::function<void(std::span<const int>,std::span<int>,unsigned,std::span<const InverseRegion>)>;
// Actual immutable GPU numeric result consumed by ordered RD. No entropy
// context, owner callbacks or normative commit authority in the provider.
struct NativeNumericChoice {std::array<int,16> q{};std::vector<uint8_t> recon;uint64_t sse{};};
struct NativeNumeric {
    std::vector<NativeNumericChoice> choices;
    std::vector<std::pair<int,std::array<int,16>>> proposals;
    uint64_t ac{},anchor_sse{};int dc{};
};
struct IntraAnchorAnalysis {int sum{},sum_squares{},first{},count{};std::array<std::array<int,15>,5> ac{};};
using IntraAnalysisExecutor=std::function<std::vector<IntraAnchorAnalysis>(std::span<const InverseRegion>)>;
using NumericBatchExecutor=std::function<std::vector<NativeNumeric>(std::span<const InverseRegion>)>;
struct NativeNumericTables {std::vector<int> levels,bases;std::vector<int64_t> norms;};
NativeNumericTables native_numeric_tables();
// Narrow result is explicitly selected by caller; unreturned fields are poison, never consumed.
// Packed reconstruction uses two int32 header fields followed by 4096
// byte pixels in aligned int storage. Only the active shape is consumed.
enum class InverseResultMode {full, reconstruction_only, packed_reconstruction};
inline constexpr size_t inverse_packed_output_ints=2+4096/sizeof(int);
inline constexpr size_t inverse_result_ints(InverseResultMode mode){
    return mode==InverseResultMode::packed_reconstruction?inverse_packed_output_ints:inverse_output_ints;
}
// Experimental ready-only I inverse seam. The caller owns physical admission
// and completion; not usable within an active checked CPU raster executor.
// Each request contains only candidates for one already resolved prediction.
struct IntraSparseCandidate {int size,qindex,identity,prediction;std::array<int,16> coeff;};
struct IntraSparseResult {int identity,status;std::array<uint8_t,4096> reconstruction;};
static_assert(sizeof(IntraSparseCandidate)==80&&sizeof(IntraSparseResult)==4104);
using IntraSparseExecutor=std::function<void(std::span<const IntraSparseCandidate>,std::span<IntraSparseResult>)>;
KeyOutput encode_key_sparse_diagnostic(uint32_t w,uint32_t h,std::span<const uint8_t> input,const char* algorithm_library,const IntraSparseExecutor&,bool diagnostics=true);
KeyOutput encode_key_declared(uint32_t w,uint32_t h,std::span<const uint8_t> input,const char* algorithm_library,const InterFrontierRunner&,bool diagnostics=true,const IntraAnalysisExecutor& intra_analysis={});
KeyOutput encode_global_p_declared(uint32_t w,uint32_t h,std::span<const uint8_t> input,std::span<const uint8_t> reference,const char* algorithm_library,const InterFrontierRunner&,bool diagnostics=true,bool split_rd=false,const InverseBatchExecutor& inverse_batch={},InverseResultMode result_mode=InverseResultMode::full,unsigned numeric_window=0,const NumericBatchExecutor& numeric_batch={});
}
