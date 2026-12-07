# HW-R5 R0 designer adversarial review and R1 disposition

Reviewed R0 HEAD 7f25f811808140520f759b81e89adeec0c945d54,
TREE ff2da9443a08a4830a3694e2708c1565a5486e9c; active R4 implementation
219fe22ee2c4b2dc2c143888d8206c27e7c49f0e, PR29–32 open.
Role: designer / non-independent self-check. Scope: actual candidate
design, DAG, migration and project source/build boundaries, not
implementation/physical qualification. R0 self verdict REWORK.

| Finding | Severity | Evidence and counterexample | R1 disposition |
|---|---|---|---|
| A01 | P1 | C01 depends only R00 yet produces common task graph; simultaneous S01 can change contract, duplicate types and write conflicts | split C01 codec native base and C02 adapter with both prerequisites; explicit ownership |
| A02 | P1 | R02 demanded multi-frame reference updates before X01; R01 scaling qualification also gates first integration. This delays actual encoding until advanced functionality | narrow provider prerequisites to actual supported numeric vertical slice; X01 staged real 2 then 4/6-frame; X02/Q01 own wider residency/scaling |
| A03 | P1 | B01 has no reconciled baseline dependency; fixed performance targets remain unconfirmed; Q01 plateau not executable without a finite search/repeat/uncertainty contract | R00 edge for actual baseline; predeclared measurement/stop rule; owner numerical and resource freeze still required |
| A04 | P1 | Candidate activation lists only owner resource confirmation and reconciliation, lacks Product/L2/DAG authority and live dependency materialization; no project ADS pin found | explicit ADS Intake/pin, independent review, staged freezes, native DAG and legal packs. Not yet authorized |
| A05 | P2 | A01 says return to Q01 after Q01 dependency, ambiguous backwards execution edge; S02 expects real full AV1 fragments before C02 | affected remeasurement within A01, actual full graph in X01, initial cost confidence/fallback |
| A06 | P2 | Resource change semantics not enough for unexpected loss; preplanned unsupported CPU variant may be confused with fault fallback | distinguish pre-admission choice vs fault; versioned plan and safe drain/fail-closed |

Residual high-impact UNKNOWN: actual full native mixed I/P dependency
frontier, cross-frame device publication, physically measured
multicore/PCIe/SM and planner cost/overlap. Existing numeric and fixed
GLOBALMV evidence cannot prove final architecture or throughput.
Owner confirmation of prospective performance/quality/resource envelope
and standard pin remains outstanding. During ADS L2 determine if any
material architectural UNKNOWN requires targeted actual evidence; no
mandatory toy demo or repeated historical reviews. R1 structural
checks only; no code, GPU runs, test/CI or independent PASS.
