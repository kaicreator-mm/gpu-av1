# HW-R5 R2 host integration preflight — M01

Scope: before Product/L2/DAG Freeze; isolate existing committed R4 source
and test feasibility of reconciliation without touching active branches.
R2 independent review #33/7482560654 accepted design only. R4 PR29–32
remain open; merge ancestry preserved in a separate research branch,
no native merge into their targets. No uncommitted N03 inclusion.

Method: use exact source parents, verify native content equals D02,
build fresh Release with bounded single build worker/per-process
virtual-memory limit; execute existing native CTest and actual fixed
GLOBALMV I/P encodes at both geometries under CPU0, compare all five
artifact hashes to accepted R4 independent oracle. No performance
promotion, new decoder or physical test. Prior dual decoder receipts
remain historical for byte-identical outputs, not new decoder runs.

The first broad Python discovery run failed: shallow clone lacked
4146be960228b10058369a2ec30a4283761e5b31 and generated CDF was absent.
Fetched exact Git object, verified expected tree, copied existing
generated CDF only after verifying its archived SHA256 against
research/g06f/integration/README.md. Reran unchanged discovery, 11/11
passed. No test deletion or weaker assertion. The standalone key
profile actual script is not a unittest and not rerun here.

Reusable lesson: clean-source build does not guarantee clean evidence
reproduction; declare and verify historic Git objects and generated
oracle artifacts as explicit prerequisites before executing tests.
Keep negative initial logs and repaired execution. No temporary cache
may substitute for durable identity. Reconcile code and run actual
consumer before claiming integration; exact scoped parity does not
prove full native mixed architecture.

Receipt: results/r2-host-preflight/receipt.json. R00 not completed;
actual R5 admission and N03 committed reconciliation still pending.
