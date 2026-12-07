# HW-R5 L2 H2 retained actual codec consumer — M03

Authority: Product Freeze 1a255d961d2b8d8aa88c2733ff064e6cebe91ac8,
Issue #35. Isolated research; final tested source 437d93502525c42eb2c93aa43d93c85d8a187757
tree bbebe1875ca27ca068bc181c780f7fe6973c99da. H2 scoped E3 PASS:
actual candidate score summary -> contextual RD -> selected reconstruction
gather -> chosen SB commit -> next actual P frame reference.

First physical run 0076fab1c26e8e7bed395466efc2dbf7ff8cfffb, 48
chroma groups/53 actual AC candidates, exact actual five-frame outputs
and two decoder libraries on both clips; two-slot pressure and rejection
witness; zero selected AC. This is negative evidence for the positive
gather hypothesis, not full PASS. Preserved raw records. The accepted
CPU ledger identified an actual 1080p P1 SB(18,13) unsplit 64x64 luma AC
winner. A bounded targeted replay added this group without changing
search or RD, reduced chroma admissions to keep at most16 groups per P.
Final run 46 groups/53 candidates; one 4096-byte selected GPU reconstruction
was gathered and committed in P1. P2 actually consumed the complete
published previous-frame host reconstruction, byte-identical to CPU
and both fresh decoder outputs. 24 output artifact comparisons,
3 reference chain comparisons and 4 fresh decoder comparisons exact.

At 640x384 two retained GPU slots were occupied, third reservation and
premature close rejected, invalid selection rejected before mutation.
Discard after actual SB expansion seal; no premature release of needed
candidate. In HD actual gather path one live retained slot. These are
distinct witnesses; existing D02 independently proves rolling numeric
two-slot gather, not actual joint codec RD. Dedicated one event credit
and isolated owner sequence prove bounded release for this scope only.
No full general deadlock proof. Actual GPU contexts retired after each P;
host-mediated immutable ref publication is the safe initial architecture,
direct device reference/future nonzero filter publication is an optional
optimization subject to explicit actual proof, not a prerequisite to
first native mixed correctness. No final throughput, resource scaling,
full motion, async failure injection, persistent device context or general
planner qualification. No new broad review or production merge.

Method: a valid result may never reach the real consumer. Keep negative
runs; use prior actual decision trace to target a positive witness,
do not force selection or weaken strategy. Distinguish proposed,
score-surviving, trial-selected and finally committed counts.
Check final product and downstream consumption, not just output transfer.
Use explicit expansion seal, bounded release capacity and exact version
provenance; do not infer general progress from one controlled sequence.
