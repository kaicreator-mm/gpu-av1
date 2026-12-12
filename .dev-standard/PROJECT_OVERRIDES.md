# Project Overrides

- Repository: kaicreator-mm/gpu-av1
- Product / Service: native AV1 encoder and elastic heterogeneous execution
- Repository profile: monorepo
- Main modules: native, research, docs, tools; proposed modularization in HW-R5
- Integration mode: version-branch
- Version integration branch pattern: version/hw-r5-r7 (active after exact R7 activation; preserve historical version/hw-r5 and version/hw-r5-r6)
- Issue-based execution DAG: enabled after authorized R7 DAG freeze and native write/readback; native blocked_by = implementation only, typed qualification gate per frozen R7 pack
- Task Issue template/profile: pinned standard, project-specific exact Task Packs
- Stacked PR policy: only real unmerged code dependency
- v4.adoption_level: A1_MANUAL_PROTOCOL
- v4.compatibility_mode: native-v4 for newly admitted R7 work; legacy R4/R5/R6 receipts/claims remain historical and unchanged
- v4.assurance.default: manual-minimum with risk-based independent review and mandatory actual validation
- v4.model_diversity.default_basis: none unless higher authority requires
- v4.interchange: disabled
- v4.reducer: disabled
- v4.controllers: disabled; manual GitHub exact-state checks
- v4.fast_path: canonical, no bypass of actual resource/codec gates
- standard_update_preference: PINNED/MANUAL
- CI profile: disabled
- Disabled reason (for `disabled`): inspected baseline has no repository CI workflow; use actual exact-SHA local/build-host validation; do not create GitHub Actions. If a required provider gate becomes applicable, configure Woodpecker prospectively and validate it, never waive it.
- Exact-SHA clean-validation fallback: clean checkout pinned commit; CMake Release native build, CTest and affected actual codec oracle/tests; fresh physical V100 and dual decoder as required by frozen task, independent validation when required; record commands, exact SHA, platform/toolchain and result in GitHub.
- v4.runtime: APPLICABLE — native runtime correctness and resource/performance evidence; actual product qualification NOT_RUN
- v4.incident: APPLICABLE — GitHub Issue evidence and corrective task; no automatic monitoring service
- v4.maintenance: APPLICABLE — supported native ABI and regression; future qualification separate
- v4.delivery.build: REQUIRED — native C++20 standalone CLI on actual admitted platform, no FFmpeg integration/runtime dependency; external validation tools only
- v4.delivery.packaging: CONDITIONAL — actual product distribution format when frozen
- v4.delivery.distribution: CONDITIONAL — no release/publication authorized by Intake
- v4.delivery.deployment: NOT_APPLICABLE — standalone CLI scope, no service deployment

## Execution and compatibility

Existing active R4 branch research/g06h-motion-inter-ac and PR29–32 retain
their original authority, scope, commits and receipts. No retroactive
ADS pin or status mutation. New R5 integration only after Owner freeze
and exact source reconciliation; no overwrite of parallel uncommitted
N03 work. This branch is adoption candidate, not an active source branch.
Prior independent R2 design evidence remains bound to exact proposal SHA;
do not promote design review to source validation.

Use native C++20, CMake and real host toolchain. Before PR readiness,
parse/build changed sources and run new and affected tests; reuse actual
same-subject equivalent local evidence. Required native/physical/independent
checks cannot be waived. No Python production hot path. Preserve C ABI;
any behavior/wire change requires explicit compatibility disposition.
Runtime logs and errors actionable and secret-safe. Library/noninteractive
CLI may use documented setup; first-run interactive UI not in scope.
No new deployment, secrets, external effects or automatic cross-project
orchestrator. No mandatory independent review of every ordinary task;
material interface/ownership/architecture changes require risk-based
review as declared, actual validation mandatory. Shared V100 lease and
idle check before context, no interrupt; if busy host work continues.
aliyun-sg temporary build/jump only; durable evidence in GitHub or approved
storage. Product/Architecture/DAG freeze and actual hardware admission
are distinct. No resource cap expansion before Product authority.
