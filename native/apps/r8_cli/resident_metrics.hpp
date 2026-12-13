#pragma once
#include "declared_pair.hpp"
#include "hetero/event_batch_queue.hpp"
#include <chrono>
#include <ostream>

namespace gav1::cli {
// Existing per-provider receipts, reduced once per ordered GOP. No polling,
// new device synchronization, or measurement-driven route change.
using MetricClock=std::chrono::steady_clock;
inline uint64_t metric_ns(MetricClock::time_point t){
    return std::chrono::duration_cast<std::chrono::nanoseconds>(MetricClock::now()-t).count();
}
struct PhaseMetrics {
    uint64_t batches{},regions{},launches{},transfers{},h2d{},d2h{},early_h2d{},early_uploads{},pool_uploads{},wall_ns{};
    void add(const ResidentNumericStats& s){
        batches+=s.batches;regions+=s.regions;launches+=s.launches;transfers+=s.transfers;
        h2d+=s.h2d;d2h+=s.d2h;early_h2d+=s.early_h2d;early_uploads+=s.early_uploads;
        pool_uploads+=s.pool_uploads;wall_ns+=s.wall_ns;
    }
    void add(const PhaseMetrics& s){
        batches+=s.batches;regions+=s.regions;launches+=s.launches;transfers+=s.transfers;
        h2d+=s.h2d;d2h+=s.d2h;early_h2d+=s.early_h2d;early_uploads+=s.early_uploads;
        pool_uploads+=s.pool_uploads;wall_ns+=s.wall_ns;
    }
    void write(std::ostream& o)const{
        o<<"{\"batches\":"<<batches<<",\"regions\":"<<regions<<",\"launches\":"<<launches
         <<",\"transfers\":"<<transfers<<",\"h2d_bytes\":"<<h2d<<",\"d2h_bytes\":"<<d2h
         <<",\"early_h2d_bytes\":"<<early_h2d<<",\"early_uploads\":"<<early_uploads
         <<",\"pool_uploads\":"<<pool_uploads<<",\"provider_ns\":"<<wall_ns<<'}';
    }
};
struct ResidentStreamMetrics {
    size_t pairs{},windows{},commits{};
    uint64_t read_ns{},pair_ns{},sink_ns{},stream_ns{},preload_ns{};
    PhaseMetrics key{},inter{};
    hetero::EventBatchStats events{};
    void add(const PersistentPair& r){
        require(r.numeric==r.commits&&r.key.batches&&r.inter.batches,"resident metrics retirement");
        ++pairs;windows+=r.windows;commits+=r.commits;read_ns+=r.read_ns;pair_ns+=r.pair_ns;preload_ns+=r.preload_ns;
        key.add(r.key);inter.add(r.inter);
    }
    void finish(size_t expected,const hetero::EventBatchStats& s,uint64_t elapsed){
        require(pairs==expected&&s.requests==s.completed&&!s.failed&&!s.unsafe
                &&s.groups==s.proved_groups&&s.requests==key.batches+inter.batches,
                "resident metrics event accounting");
        events=s;stream_ns=elapsed;
    }
    void write(std::ostream& o)const{
        // Host-observed sums across concurrent lanes/groups, not hardware
        // busy time, and not additive to elapsed stream time.
        o<<"{\"schema\":\"r8.native-resident.metrics.v1\",\"pairs\":"<<pairs
         <<",\"windows\":"<<windows<<",\"commits\":"<<commits
         <<",\"stream_ns\":"<<stream_ns<<",\"lane_read_ns\":"<<read_ns
         <<",\"lane_pair_ns\":"<<pair_ns<<",\"lane_preload_ns\":"<<preload_ns
         <<",\"ordered_sink_ns\":"<<sink_ns<<",\"key\":";
        key.write(o);o<<",\"inter\":";inter.write(o);
        o<<",\"event\":{\"requests\":"<<events.requests<<",\"groups\":"<<events.groups
         <<",\"merged\":"<<events.merged<<",\"units\":"<<events.units
         <<",\"peak_inflight\":"<<events.peak_inflight<<",\"peak_jobs\":"<<events.peak_jobs
         <<",\"launches\":"<<events.launches<<",\"descriptor_bytes\":"<<events.descriptor_bytes
         <<",\"collect_ns\":"<<events.collect_ns<<",\"slot_wait_ns\":"<<events.slot_wait_ns
         <<",\"submit_ns\":"<<events.submit_ns<<",\"proof_wait_ns\":"<<events.proof_wait_ns
         <<",\"max_queue_ns\":"<<events.max_queue_ns<<",\"poll_calls\":"<<events.poll_calls
         <<",\"pending_polls\":"<<events.pending_polls<<",\"peak_outstanding\":"<<events.peak_outstanding
         <<",\"sealed_full\":"<<events.sealed_full<<",\"sealed_pressure\":"<<events.sealed_pressure
         <<",\"sealed_deadline\":"<<events.sealed_deadline<<"}}";
        require(bool(o),"resident metrics output");
    }
};
}
