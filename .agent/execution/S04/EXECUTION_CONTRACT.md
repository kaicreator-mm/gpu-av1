Implement actual neutral CPU graph coordinator over S02 and direct R01
CpuProvider, not nested ordinary FIFO. Slice01 bounded single host
storage/epoch, pre-reserved all live version bytes, ordinary transient
credits and actual proof-gated publish/reader/commit/retire. Independent
commit domains and rolling ready frontier; no predicted-time authority.
Initial immutable input owned by coordinator; use explicit bounded
provider/control reservation. Failure quiesce and quarantine. Subsequent
slices multi-epoch reuse, broader release path and real score adapter
witness, full resource/overhead and pressure coverage. No CUDA or codec
algorithm changes; C01 blocked until S06. Required scoped review only
after complete S04.
