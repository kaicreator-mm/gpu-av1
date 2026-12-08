# HW-R5 R4 — generic graph generation and optimization

Planning candidate, NOT ACTIVATED. See Product, L2 and activation documents.

| Node | Concern | Dependencies | Review |
|---|---|---|---|
| R4-F01 | 精确基线恢复与通用框架整合 | — | required |
| R4-F02 | 中立任务、数据、实现与设备契约 | R4-F01 | required |
| R4-G01 | 从任务声明生成语义图 | R4-F02 | recommended |
| R4-O02 | 图变换合法性与等价性验证 | R4-F02 | required |
| R4-O03 | 硬件实测成本与资源竞争模型 | R4-F02 | recommended |
| R4-G02 | 生成逻辑执行图与等价候选 | R4-G01, R4-O02 | recommended |
| R4-G03 | 自动生成物理调度图 | R4-G02, R4-O03 | required |
| R4-O01 | 通用调度图优化规则 | R4-G03, R4-O02 | required |
| R4-E01 | 生成图原生异构执行闭环 | R4-G03, R4-O02 | required |
| R4-O04 | 多策略组合与全局吞吐寻优 | R4-O01, R4-E01, R4-O03 | recommended |
| R4-E02 | 运行时反馈与有界在线调整 | R4-E01, R4-O03 | required |
| R4-E03 | 通用调度系统累计实机资格 | R4-O04, R4-E02 | required |
| R4-V01 | AV1 Session 与任务声明适配 | R4-E03 | required |
| R4-V02 | AV1 自动生成与优化调度图真实闭环 | R4-V01 | required |
| R4-V03 | 真实视频完整编码与端到端吞吐寻优 | R4-V02 | required |
| R4-V04 | 持续运行、通用性与最终产品验收 | R4-V03 | required |

```mermaid
flowchart TD
  R4_F01["R4-F01 精确基线恢复与通用框架整合"]
  R4_F02["R4-F02 中立任务、数据、实现与设备契约"]
  R4_G01["R4-G01 从任务声明生成语义图"]
  R4_O02["R4-O02 图变换合法性与等价性验证"]
  R4_O03["R4-O03 硬件实测成本与资源竞争模型"]
  R4_G02["R4-G02 生成逻辑执行图与等价候选"]
  R4_G03["R4-G03 自动生成物理调度图"]
  R4_O01["R4-O01 通用调度图优化规则"]
  R4_E01["R4-E01 生成图原生异构执行闭环"]
  R4_O04["R4-O04 多策略组合与全局吞吐寻优"]
  R4_E02["R4-E02 运行时反馈与有界在线调整"]
  R4_E03["R4-E03 通用调度系统累计实机资格"]
  R4_V01["R4-V01 AV1 Session 与任务声明适配"]
  R4_V02["R4-V02 AV1 自动生成与优化调度图真实闭环"]
  R4_V03["R4-V03 真实视频完整编码与端到端吞吐寻优"]
  R4_V04["R4-V04 持续运行、通用性与最终产品验收"]
  R4_F01 --> R4_F02
  R4_F02 --> R4_G01
  R4_F02 --> R4_O02
  R4_F02 --> R4_O03
  R4_G01 --> R4_G02
  R4_O02 --> R4_G02
  R4_G02 --> R4_G03
  R4_O03 --> R4_G03
  R4_G03 --> R4_O01
  R4_O02 --> R4_O01
  R4_G03 --> R4_E01
  R4_O02 --> R4_E01
  R4_O01 --> R4_O04
  R4_E01 --> R4_O04
  R4_O03 --> R4_O04
  R4_E01 --> R4_E02
  R4_O03 --> R4_E02
  R4_O04 --> R4_E03
  R4_E02 --> R4_E03
  R4_E03 --> R4_V01
  R4_V01 --> R4_V02
  R4_V02 --> R4_V03
  R4_V03 --> R4_V04
```

Machine-readable DAG and per-task packs are the proposed planning authority, not the live native DAG. All material work requires exact authority and native admission after freeze.
