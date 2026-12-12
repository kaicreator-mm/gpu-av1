# Scope
Reuse ScoreWave state/counters/consume/poison, motion_frontier.prepare, existing Dispatch and codec/provider ownership. Add an opt-in deferred motion dispatch adapter and host tests. The provider owns actual enqueue/collect and event lifetime; no second neutral scheduler. No new cross-leaf lookahead or speculative entropy state.
