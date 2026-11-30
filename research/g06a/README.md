# G06-A — isolated CPU synthetic research prototypes

Scope: #8, independent admission comment 7272698243; accepted design c330491719b847627e2305cebf0937f160e46565. These are synthetic research primitives, not an AV1 encoder, CUDA implementation, normative compliance test, or performance claim. No third-party imports or LLM calls. Python standard library only. Independent acceptance pending source freeze and fresh blind tests.

Run: `python3 -B research/g06a/candidate.py X01-A < input.json` (or X03-A / X07-A). One raw input via stdin, one exact JSON object via stdout. Domain invalidity is a JSON result, process errors are not normal rejection. No case identifier or expected result is input. X01 integer group-charged search includes a separately bounded full-universe diagnostic comparator; X03 implements full copy and sparse overlay; X07 models finite event dispatch and leases, not device progress. Logical state byte budgets are abstract, not Python RSS. Python selected for reference-level research, not proposed codec language.

## Reproduce public tests (Linux)

Obtain the public ZIP from #7 comment 7272302100 / Drive. Verify SHA256 90cc590038605f4bb8005c12a5d384a142dc984969afe2624badedd831134f7f before extraction into a fresh directory QUALIFICATION. Run:

```sh
python3 QUALIFICATION/compare.py --selftest
python3 tools/oracle/prepare_public_inputs.py QUALIFICATION PUBLIC_INPUTS
python3 -m py_compile research/g06a/*.py
unshare -n -- python3 -B research/g06a/test_developer.py
python3 research/g06a/run_public.py PUBLIC_INPUTS RESULTS.json
python3 QUALIFICATION/compare.py --results RESULTS.json
sha256sum RESULTS.json
```

Runner requires Linux permission for a network namespace and fails if unavailable; never silently drops isolation. Per invocation: 10 CPU seconds, 15 wall seconds, 256 MiB address space, 8 MiB file size cap, rejects stderr over 1 MiB, zero core limit; candidate launched with sanitized environment and fresh working directory. No claim of evaluator-exclusive filesystem isolation; independent evaluator must provide it for new hidden expectations. Exact JSON integers preserved. Public results only; no hidden drafts accessed or copied. Public runner is not the independent evaluator.

## Independent handoff

Freeze repository HEAD/tree and exact source/runtime hashes first. Independent non-writer generates new hidden cases and expected outcomes from accepted contracts (not candidate outputs), records bytes/hash/count before running, qualifies its own bounded adapter and isolation, runs public and fresh hidden suites, and publishes a formal exact-head decision. No reuse of old held-out drafts as blind evidence. A genuine contract issue must be explicitly distinguished from a candidate defect. No full G05/G07 admission, no GPU algorithm experiments under this gate.
