# HW-R5 R5 — SVT-inspired GPU-native encoder

Owner direction confirmed; exact design review and native activation pending.

| Node | Task | Dependencies | Review |
|---|---|---|---|
| R5-A01 | SVT-AV1资产与精确基线核定 | — | required |
| R5-A02 | 编码语义与任务图接缝 | R5-A01 | required |
| R5-B00 | 独立素材和公平基准 | — | recommended |
| R5-B01 | GPU 帧池和参考驻留 | R5-A02 | recommended |
| R5-B02 | 分层开放环运动估计 | R5-A02 | recommended |
| R5-B03 | 多阶段模式决策与候选粗筛 | R5-A02, R5-B02 | recommended |
| R5-B04 | 原生变换量化与批量重建 | R5-A02 | recommended |
| R5-B05 | GPU RD与编码重建闭环 | R5-B01, R5-B03, R5-B04 | required |
| R5-B06 | 环路滤波和参考版本 | R5-B01, R5-B04 | recommended |
| R5-C01 | 成熟码率控制与熵编码 | R5-A01, R5-A02 | recommended |
| R5-C02 | 长GOP及多帧依赖 | R5-B05, R5-B06, R5-C01 | required |
| R5-D01 | 全局异构流水线与真实持续执行 | R5-C02, R5-B00 | required |
| R5-E01 | 多内容等质量验收和交付 | R5-D01 | required |

13 nodes, 19 edges. See packs and activation.

B00 is native prerequisite of D01, sole product candidate timing/selection owner. Earlier module work only correctness/local fixed diagnostics. D01 seals candidate/config/protocol before E01 independent holdout; no holdout retuning or premature promotion. INHERITANCE matrix original regression mandatory. Topology unchanged.
