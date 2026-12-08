# HW-R5 R4 unified reuse catalog

Owner-authorized non-authority index, pinned to 3543a798764ee7c052a2c1e6e867331c3e2f77eb. 32 grouped assets; all 16 frozen tasks mapped. JSON is single catalog; this view is generated from it. No new task, dependency, gate or scope amendment. Do not change frozen Task Packs or native DAG. Existing authority, current claim, license and actual validation prevail. Reuse in order direct -> adapt -> reference -> material gap; negative evidence retained. Prioritize P0 current contracts/graph/compiler/cost assets; codec assets held until E03; external leads are reference-only until checked. Update catalog as existing task learning, not a separate workflow or requirement to audit every asset. Exact Git objects checked for internal paths; historical scope only.

| Asset | Category | Reuse | Consumers |
|---|---|---|---|
| C01 中立任务、资源与完成证明 | CODE | DIRECT | R4-F02, R4-O02, R4-E01 |
| C02 主机发现、cgroup 与准入 | CODE | DIRECT | R4-F02, R4-O03, R4-G03, R4-E01 |
| C03 统一 Planner | CODE | ADAPT | R4-F02, R4-G01, R4-G02, R4-G03, R4-O04 |
| C04 中立 CPU 图执行 | CODE | DIRECT | R4-G03, R4-E01, R4-E03 |
| C05 CPU 线程池与内存池 | CODE | DIRECT | R4-E01, R4-E03 |
| C06 CUDA 原生后端与 DMA | CODE | DIRECT | R4-F02, R4-G03, R4-E01, R4-E03 |
| C07 物理计划绑定与执行 | CODE | ADAPT | R4-G03, R4-E01, R4-E02 |
| C08 异构滚动前沿、事件与生命周期 | CODE | DIRECT | R4-O01, R4-O02, R4-E01, R4-E02 |
| C09 合批与布局选择 | ALGORITHM | ADAPT | R4-G02, R4-O01, R4-O04 |
| C10 FeedbackBook 与 DeviceFeedbackSession | CODE | ADAPT | R4-O03, R4-E02, R4-O04 |
| C11 HPM 监控 | CODE | ADAPT | R4-O03, R4-E02, R4-E03, R4-V03, R4-V04 |
| D01 G04 版本引用图与原语 | DESIGN | REFERENCE | R4-F02, R4-G01, R4-O02, R4-V01 |
| D02 数值准备和因果提交分离 | DESIGN | REFERENCE | R4-F02, R4-G01, R4-O01, R4-O02, R4-V01 |
| D03 原生持续准入与数据所有权方法 | EXPERIENCE | REFERENCE | R4-F01, R4-F02, R4-E01, R4-E03, R4-V01, R4-V02 |
| D04 硬件架构和资源约束 | DESIGN | REFERENCE | R4-F02, R4-O03, R4-G03, R4-O04 |
| A01 抽象事件图及事务原型 | ALGORITHM | REFERENCE | R4-G01, R4-O02, R4-O01, R4-E03 |
| A02 历史异步、批量和驻留策略 | ALGORITHM | REFERENCE | R4-O01, R4-E01, R4-O04, R4-V02 |
| A03 CUDA Graph / Copy 粒度 | RESEARCH | REFERENCE | R4-O03, R4-O01, R4-O04, R4-E01 |
| A04 早期工具链及故障验证 | RESEARCH | REFERENCE | R4-F01, R4-E01, R4-E03, R4-V04 |
| E01 硬件监控与有效能力 | EVIDENCE | REFERENCE | R4-O03, R4-G03, R4-O04, R4-E03 |
| E02 资源竞争、控制开销与负结果 | EVIDENCE | REFERENCE | R4-O03, R4-O01, R4-O04, R4-E02, R4-E03 |
| E03 长期流水线、驻留及路由 | EVIDENCE | REFERENCE | R4-G03, R4-O01, R4-O02, R4-E01, R4-O04, R4-E03 |
| E04 设备连续执行与生命周期取舍 | EVIDENCE | ADAPT | R4-G02, R4-O01, R4-O02, R4-E01, R4-O04 |
| E05 测量及基线协议 | EXPERIENCE | REFERENCE | R4-O03, R4-O04, R4-E03, R4-V03, R4-V04 |
| E06 F01 精确集成和恢复 | EVIDENCE | DIRECT | R4-F01, R4-F02, R4-E03 |
| T01 中立图与资源验证工具 | ORACLE | ADAPT | R4-F02, R4-G01, R4-O02, R4-G02, R4-G03, R4-E01, R4-E02, R4-E03 |
| V01 原生 AV1 ABI 与 Session | CODE | ADAPT | R4-V01, R4-V02, R4-V03 |
| V02 原生算术、CDF、熵及 RD | CODE | ADAPT | R4-V01, R4-V02, R4-V03 |
| V03 历史真实视频与 FFmpeg 桥接 | CODE | ADAPT | R4-V02, R4-V03, R4-V04 |
| V04 独立编码及解码验证 | ORACLE | ADAPT | R4-V01, R4-V02, R4-V03, R4-V04 |
| P01 历史62条研究来源与复用审核 | RESEARCH | REFERENCE | R4-O01, R4-O04, R4-V01, R4-V02, R4-V03 |
| P02 外部通用调度研究入口 | RESEARCH | RESEARCH_LEAD | R4-F02, R4-G01, R4-O02, R4-G03, R4-O01, R4-O03, R4-O04, R4-E01 |

## Consumer view

- R4-F01: D03, A04, E06
- R4-F02: C01, C02, C03, C06, D01, D02, D03, D04, E06, T01, P02
- R4-G01: C03, D01, D02, A01, T01, P02
- R4-O02: C01, C08, D01, D02, A01, E03, E04, T01, P02
- R4-O03: C02, C10, C11, D04, A03, E01, E02, E05, P02
- R4-G02: C03, C09, E04, T01
- R4-G03: C02, C03, C04, C06, C07, D04, E01, E03, T01, P02
- R4-O01: C08, C09, D02, A01, A02, A03, E02, E03, E04, P01, P02
- R4-E01: C01, C02, C04, C05, C06, C07, C08, D03, A02, A03, A04, E03, E04, T01, P02
- R4-O04: C03, C09, C10, D04, A02, A03, E01, E02, E03, E04, E05, P01, P02
- R4-E02: C07, C08, C10, C11, E02, T01
- R4-E03: C04, C05, C06, C11, D03, A01, A04, E01, E02, E03, E05, E06, T01
- R4-V01: D01, D02, D03, V01, V02, V04, P01
- R4-V02: D03, A02, V01, V02, V03, V04, P01
- R4-V03: C11, E05, V01, V02, V03, V04, P01
- R4-V04: C11, A04, E05, V03, V04

See REUSE_CATALOG.json for exact source locations and limitations. F02 existing active branch may reference this pinned index without rewriting its claim or native source. Integrate doc-only base advance by normal exact currentness at task integration; no implementation dispatch changed.
