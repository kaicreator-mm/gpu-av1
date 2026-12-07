# HW-R5 R2 frozen planning DAG

Frozen Product and L2 as bound in JSON. This is immutable planning topology; live state is GitHub native dependencies. R4 remains historical and is not mutated.

Single-writer admission: logical controller chatgpt-web:gpu-av1-r5-control, session gpu-av1-r5-current; other sessions request dispatch, never independently claim. Shared file ownership per Task Pack; S01 owns root CMake, later serialized integration handoff; C01 may add module-local targets but no root edits. Active overlapping path writers prohibited. A01 source scope requires measured path-specific authority amendment. No source work before actual native graph readback and current claim.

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
  R00 --> B01
  R00 --> S01
  R00 --> C01
  C01 --> C02
  S01 --> C02
  S01 --> R01
  S01 --> R02
  S01 --> S02
  C02 --> X01H
  R01 --> X01H
  S02 --> X01H
  X01H --> X01
  R02 --> X01
  X01H --> S03
  X01 --> X02
  X01H --> I01
  B01 --> Q01
  S03 --> Q01
  X02 --> Q01
  Q01 --> A01
  Q01 --> Q02
  A01 --> Q02
  I01 --> Q02
```

| Node | Dependencies | Review | Environment | Task Pack |
|---|---|---|---|---|
| R00 | — | not-required | host | [R00](task-packs/R00.json) |
| B01 | R00 | recommended | host_then_admitted_v100 | [B01](task-packs/B01.json) |
| S01 | R00 | required | host | [S01](task-packs/S01.json) |
| C01 | R00 | required | host | [C01](task-packs/C01.json) |
| C02 | C01, S01 | recommended | host | [C02](task-packs/C02.json) |
| R01 | S01 | recommended | host | [R01](task-packs/R01.json) |
| R02 | S01 | required | host_then_admitted_v100 | [R02](task-packs/R02.json) |
| S02 | S01 | required | host | [S02](task-packs/S02.json) |
| X01H | C02, R01, S02 | required | host | [X01H](task-packs/X01H.json) |
| X01 | X01H, R02 | required | host_then_admitted_v100 | [X01](task-packs/X01.json) |
| S03 | X01H | recommended | host | [S03](task-packs/S03.json) |
| X02 | X01 | required | host_then_admitted_v100 | [X02](task-packs/X02.json) |
| I01 | X01H | required | host | [I01](task-packs/I01.json) |
| Q01 | B01, S03, X02 | recommended | admitted_idle_v100 | [Q01](task-packs/Q01.json) |
| A01 | Q01 | recommended | host_then_admitted_v100 | [A01](task-packs/A01.json) |
| Q02 | Q01, A01, I01 | required | host_then_admitted_v100 | [Q02](task-packs/Q02.json) |
