# R8 task DAG — implementation focus

Canonical task contracts: TASK_DAG.json (12 nodes, 12 implementation edges, 17 qualification edges). Each node embeds its bounded execution pack; do not create an additional per-task design review. The two dependency classes remain independent. After accepted integrated R00, all eight implementation lanes can claim and dispatch CPU implementation with satisfied implementation predecessors, exact JIT and disjoint writes, even if qualification predecessors are OPEN. Qualification/physical dispatch and terminal acceptance require accepted typed qualification predecessors, exact current producer evidence and applicable JIT/budget; physical starts also require live guard. Formal nodes require both relations and separate authority. E02 runnable vertical slice may be exercised early as implementation evidence, not qualification.

| Node | Implementation predecessors | Qualification predecessors | Main outcome |
|---|---|---|---|
| R00 | — | — | Actual historical capability integration and runnable base |
| B01 | R00 | R00 | CPU/GPU high-frequency variants |
| B02 | R00 | R00 | Legal fused resident GPU chains |
| C01 | R00 | B01, B02 | AV1 async resident dataflow |
| D01 | R00 | R00 | Persistent CPU entropy and ordered consumption |
| E01 | R00 | C01, D01 | Dynamic choice, capacity and long windows |
| E02 | R00 | C01, D01, E01 | Native CLI full path |
| F01 | R00 | E02 | Original regression, mandatory generated graph and physical fault |
| F02 | R00 | E02, E01 | Actual two-source integrated diagnostics |
| F03 | F01, F02 | F01, F02 | Formal single candidate freeze |
| F04 | F03 | F03 | Sealed holdout |
| F05 | F04 | F04 | Final native delivery |

R00 controller source adoption is limited to the exact 58-path inherited object union in INHERITANCE.json; this is not new source edit authority. Verify complete prospective/actual tree; conflict resolution requires explicit path-specific serialized handoff, exact resolution and affected tests. No new GPU work.

Priority: implement B01/B02 and early E02 runnable integration; profile D01 before optimizing; keep C01/E01 small and reuse neutral runtime. F01 and F02 implementation can prepare independently. No speculative full algorithm matrix. Each change should name an observed bottleneck, testable hypothesis, affected correctness and result/negative. Fix ordinary failures directly within budget. Formal closure unchanged, no version churn.

Reuse-first: each lane consumes R00's mapped historical implementations, hardware research and experience before adding code. Prefer existing mechanisms and targeted refinements; no extra inventory node, per-task review or version churn.

Status: owner-frozen design pending material independent review; not active until material independent exact design acceptance and native activation/source admission. Prior R7 unfinished branches parked, not accepted by inheritance.
