#pragma once
#include "gav1/data.h"
#include <array>
#include <cstdint>
#include <limits>
#include <memory>
#include <span>
#include <vector>
namespace gav1 {
// Exact scoped identity; no content hash in the native hot path. The owner
// assigns generation-qualified IDs to immutable input buffers.
struct FrameDeleter {void operator()(gav1_frame* f) const noexcept{gav1_frame_destroy(f);}};
using FrameOwner=std::unique_ptr<gav1_frame,FrameDeleter>;
// Single-owner frame epoch contract for one closed GOP. P03 must certify
// all device/CPU readers completed before retire_reads; no physical event
// or concurrent access is implemented by this data-only class.
class FramePair {
public:
    void begin(FrameOwner);
    gav1_frame_view source() const;
    gav1_frame_view reference() const;
    void retire_reads();
    void publish(FrameOwner);
    void reset();
    bool active() const noexcept{return bool(source_);}
    bool has_reference() const noexcept{return bool(reference_);}
private:
    FrameOwner source_,reference_;
    uint64_t next_{};
    bool retired_{};
};
struct BufferId {
    uint64_t epoch{}, generation{};
    uint32_t slot{};
    bool operator==(const BufferId&) const = default;
};
struct TaskId {
    uint64_t frame{},reference{}; // UINT64_MAX means key/no reference
    BufferId source{},prediction{};
    uint32_t sb{},ordinal{},variant{},policy{};
    uint16_t leaf_x{},leaf_y{},leaf_size{},tx_x{},tx_y{},tx_size{};
    int16_t mv_y{},mv_x{};
    uint8_t plane{},qindex{},partition{},zero{};
    bool operator==(const TaskId&) const = default;
};
struct CandidateHandle {
    uint32_t slot{};
    uint64_t generation{},arena{};
    bool operator==(const CandidateHandle&) const = default;
};
enum class ResultState : uint8_t {empty,reserved,in_flight,ready};
struct NumericResult {
    gav1_sparse_coeff coeff{};
    uint64_t sse{};
    uint16_t pixels{};
    std::array<uint8_t,4096> recon{};
};
// Single-owner contract, no internal locking. P03 serializes transitions
// and relates publish/release to completed device events. No pointer to
// storage survives retirement. Capacity counts actual slot storage.
class CandidateArena {
public:
    explicit CandidateArena(size_t slots,size_t byte_cap);
    CandidateHandle reserve(const TaskId&,std::span<const TaskId> consumers);
    void begin(CandidateHandle);
    void publish(CandidateHandle,const NumericResult&);
    const NumericResult& acquire(CandidateHandle,const TaskId&);
    void complete(CandidateHandle,const TaskId&);
    void release(CandidateHandle);
    CandidateArena(const CandidateArena&)=delete;
    CandidateArena& operator=(const CandidateArena&)=delete;
    void finish() const;
    size_t live() const noexcept{return live_;}
    size_t allocated_bytes() const noexcept{return slots_.capacity()*sizeof(Slot);}
private:
    struct Slot {
        uint64_t generation{};
        TaskId producer{};
        std::array<TaskId,8> consumers{};
        uint8_t count{},pending{},active{},finished{};
        ResultState state{ResultState::empty};
        NumericResult value{};
    };
    std::vector<Slot> slots_;
    size_t live_{};
    uint64_t id_{};
    Slot& at(CandidateHandle);
    static unsigned find(const Slot&,const TaskId&);
};
}
