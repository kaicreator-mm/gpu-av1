# HW-R5 R7 parallel task DAG

Implementation dependencies control entry; qualification dependencies control integrated acceptance. No premature PASS. Local code and CPU checks can run independently; physical runs use current capacity, nonoverlapping claims, existing exclusive guard where required. D04/E01/E02 retain gates.

| Node | Goal | Implementation prerequisites | Qualification prerequisites |
|---|---|---|---|
| R00 | R6 资产承接与并行实施入口 | — | — |
| A01 | 轻量测量服务与性能反馈 | R00 | R00 |
| A02 | 历史回归与验收证据索引 | R00 | R00 |
| B01 | 帧级批量运动搜索 | R00 | — |
| B02 | 批量变换与 RD 原生计算 | R00 | — |
| B03 | 驻留与异步传输流水线 | R00 | — |
| B04 | 内容自适应候选与质量预算 | R00 | B01, B02 |
| C01 | 异构就绪队列与批提交 | R00 | B01, B02, B03 |
| C02 | 实测成本与容量寻优 | R00 | C01, B04 |
| C03 | 持续异构流水线与多窗口汇聚 | R00 | C02 |
| D01 | 原生独立 CLI 交付 | R00 | C03 |
| D02 | 原始策略与故障回归 | R00 | A02, D01 |
| D03 | 完整素材诊断 Pareto 选择 | R00 | C03, D01, A01, B04 |
| D04 | 正式固定 GOP 候选冻结 | D02, D03 | D02, D03 |
| E01 | 独立素材正式资格验证 | D04 | D04 |
| E02 | 最终集成验收与发布边界 | E01 | E01 |

16 nodes, 16 implementation edges, 21 qualification edges, both acyclic. Track implementation / actual validation / independent or scoped acceptance separately. Closed negative research counts only where explicitly allowed, never product acceptance.

Native blocked_by = implementation only; typed qualification checks at qualification dispatch/acceptance/terminal. Existing shared/project GPU guards and atomic attempt reservation retained for all actual GPU invocations. See L2 and activation.
