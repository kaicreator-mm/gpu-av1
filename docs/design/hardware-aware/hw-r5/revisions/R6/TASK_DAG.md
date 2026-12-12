# HW-R5 R6 Task DAG

Owner direction confirmed, design candidate not activated. 16 nodes / 22 edges. Historic R5 11/13 scoped; R6 starts 0/16 accepted, no active task until freeze.

| Node | Task | Dependencies | Closure |
|---|---|---|---|
| R6-R00 | 继承资产与源代码集成 | root | Mandatory actual PASS or HOLD |
| R6-A01 | 硬件测量与公平诊断协议 | R6-R00 | Mandatory actual PASS or HOLD |
| R6-A02 | 历史回归与验收证据索引 | R6-R00 | Mandatory actual PASS or HOLD |
| R6-B01 | 帧级批量运动搜索 | R6-A01 | Bounded positive/negative |
| R6-B02 | 批量变换与 RD 原生计算 | R6-A01 | Bounded positive/negative |
| R6-B03 | 驻留与异步传输流水线 | R6-A01 | Mandatory actual PASS or HOLD |
| R6-B04 | 内容自适应候选与质量预算 | R6-B01, R6-B02 | Bounded positive/negative |
| R6-C01 | 异构就绪队列与批提交 | R6-B01, R6-B02, R6-B03 | Mandatory actual PASS or HOLD |
| R6-C02 | 实测成本与容量寻优 | R6-C01, R6-B04 | Bounded positive/negative |
| R6-C03 | 持续异构流水线与多窗口汇聚 | R6-C02 | Mandatory actual PASS or HOLD |
| R6-D01 | 原生 CLI 与 FFmpeg 交付接缝 | R6-C03 | Mandatory actual PASS or HOLD |
| R6-D02 | 原始策略与故障回归 | R6-A02, R6-D01 | Mandatory actual PASS or HOLD |
| R6-D03 | 完整素材诊断 Pareto 选择 | R6-C03, R6-D01 | Bounded positive/negative |
| R6-D04 | 正式固定 GOP 候选冻结 | R6-D02, R6-D03 | Mandatory actual PASS or HOLD |
| R6-E01 | 独立素材正式资格验证 | R6-D04 | Mandatory actual PASS or HOLD |
| R6-E02 | 最终集成验收与发布边界 | R6-E01 | Mandatory actual PASS or HOLD |

Exact deliverables, gates, ownership and finite budgets in TASK_DAG.json and task-packs.

Focused P1 correction: A01 bootstrap is capped at 16 individual physical invocations across two sources, 8/source (2 calibration singles + up to 3 pairs). All started attempts count; no automatic retries or extension. Every subsequent diagnostic JIT seals total attempts within the node ceiling; formal54 remains separate. R00 reconciles historical labels, claims and receipt identity without rewriting history.

## Prospective resource policy
See [RESOURCE_LEASE.md](RESOURCE_LEASE.md) for cooperative shared development admission versus exclusive formal/legacy mode. Historical R00 terminal unchanged; no new DAG nodes or edges, no budget or acceptance threshold changes. Pending independent review, exact freeze and native pack reconciliation.
