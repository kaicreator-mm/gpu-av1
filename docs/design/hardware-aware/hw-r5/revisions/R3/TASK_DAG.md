# HW-R5 R3 — 调度优先

Owner authorized; R2 remains immutable. Native dependency readback required before activation.

```mermaid
flowchart TD
  R00["R00 精确集成与迁移基线"]
  B01["B01 资源与吞吐测量合同"]
  S01["S01 中立任务契约与硬件能力模型"]
  C01["C01 原生 AV1 I/P Session 与语义生产基础"]
  C02["C02 AV1 语义图适配与能力注册"]
  R01["R01 独立持续执行运行时与 CPU Provider"]
  R02["R02 CUDA/DMA Provider 与驻留数据空间"]
  S02["S02 弹性执行图生成器"]
  X01H["X01H 真实原生 CPU 弹性执行闭环"]
  X01["X01 真实原生 CPU/GPU 异构闭环"]
  S03["S03 运行反馈与有界在线重规划"]
  X02["X02 跨帧并行与端到端数据驻留"]
  I01["I01 原生 FFmpeg 集成"]
  Q01["Q01 资源扩展与实际吞吐寻优"]
  A01["A01 实测瓶颈定向优化"]
  Q02["Q02 最终完整编码与产品验收"]
  S04["S04 中立 CPU 执行图实际闭环"]
  S05["S05 中立 CPU/GPU/DMA 持续执行与数据驻留"]
  S06["S06 调度系统累计实际验收与阶段门"]
  A01 --> Q02
  B01 --> Q01
  B01 --> S06
  C01 --> C02
  C02 --> X01H
  I01 --> Q02
  Q01 --> A01
  Q01 --> Q02
  R00 --> B01
  R00 --> C01
  R00 --> S01
  R01 --> S04
  R01 --> X01H
  R02 --> S05
  R02 --> X01
  S01 --> C02
  S01 --> R01
  S01 --> R02
  S01 --> S02
  S02 --> S04
  S02 --> X01H
  S03 --> Q01
  S03 --> S06
  S04 --> S03
  S04 --> S05
  S05 --> S06
  S06 --> C01
  X01 --> X02
  X01H --> I01
  X01H --> X01
  X02 --> Q01
```

| Task | Predecessors |
|---|---|
| R00 | — |
| B01 | R00 |
| S01 | R00 |
| C01 | R00, S06 |
| C02 | C01, S01 |
| R01 | S01 |
| R02 | S01 |
| S02 | S01 |
| X01H | C02, R01, S02 |
| X01 | X01H, R02 |
| S03 | S04 |
| X02 | X01 |
| I01 | X01H |
| Q01 | B01, S03, X02 |
| A01 | Q01 |
| Q02 | Q01, A01, I01 |
| S04 | R01, S02 |
| S05 | S04, R02 |
| S06 | B01, S03, S05 |
