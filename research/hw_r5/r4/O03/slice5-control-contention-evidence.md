# O03 slice5 actual reference calibration and holdout

Tested b5e7ded94ef893a6e81f054fccbc51b170c5a1e2 blob e1249d013205ba2243384dc621a45027924a9b66, V100 job job_01M9BK7MDN002DKZ8EE33HGJRF exit0 24/24 (20 contention +4 control), exact proof counts, bytes/oracle and teardown, original manifests checked before/after, no swap growth. Readback job job_01M9BKAG4Z00K0WW5EWZMVKZM4 verified replay manifest and 24 rows. Leases released on exit. Full raw JSON rows and raw hashes committed; original trace and media remain on V100. Prior slice4 retained separately.

- cpu_span_ns joint/isolated 1.0707–1.1571 (four matched region/repeat pairs, descriptive).
- gpu_span_ns joint/isolated 2.0371–2.0982 (four matched region/repeat pairs, descriptive).
- up_span_ns joint/isolated 0.9778–1.0255 (four matched region/repeat pairs, descriptive).
- down_span_ns joint/isolated 1.9194–1.9573 (four matched region/repeat pairs, descriptive).
- up_event_ns joint/isolated 0.9959–1.0046 (four matched region/repeat pairs, descriptive).
- down_event_ns joint/isolated 0.9981–1.0011 (four matched region/repeat pairs, descriptive).
- calibration: HOST/OFF whole service ratio 0.9920; owner CPU HOST 382.459 ms, residual 67.720 ms; 47247 events, fixed 5242880 bytes.
- holdout: HOST/OFF whole service ratio 1.0355; owner CPU HOST 380.746 ms, residual 68.651 ms; 47965 events, fixed 5242880 bytes.

Learning: GPU owner span doubles under joint demand while DMA event durations almost unchanged; D2H owner span almost doubles while device-event bracket remains stable. Queue/control/competition must be separate scoped cost subjects, not one physical slowdown multiplier. Owner span includes wait/control, event bracket is not engine busy. CPU pressure changes across regions; don't treat paired ratios as universal constants. OFF/HOST service effect varies sign between regions; monitoring overhead is not zero and one pair/region is not a bound. Keep nested preparation/validation out of disjoint phase sum. No inference of SM active or physical engine overlap; no new cost qualification, caps or threshold. Current R4 provider identity/applicability binding and conservative uncertainty, affected integration remain. All selection was prospective, no tuning on holdout. 
