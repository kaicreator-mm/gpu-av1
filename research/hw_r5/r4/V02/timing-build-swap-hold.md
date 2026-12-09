# V02 queue timing integration — actual build pass, host swap gate hold

Tested source ff6b20ddcc9ea755ac9fcefa877ee31c1cf195b9, tree 51ffdd279e0e7fa884a66630399f064ff0f4f74e, native 85c6e2ff1a940d348482ee9cfb1043f3bec74af4. R4 formal 13/16, V02 active. No performance or qualification promotion.

Initial read-only job job_01M9DC1D3A00Q2THZK78TBMKKB: MemAvailable 53464928 KiB, 312G free/77% disk occupancy, CPU and memory PSI avg10=0, GPU 0 MiB/0%, both leases idle. Six incremental files (four native and two research) transferred via temporary relay, Git blob identities checked; actual builds only on cc under both leases. Exact native tree verified.

Actual job job_01M9DC3FQP00VEQ4Y4EGF9TVEX: owned and integrated CMake builds both PASS, owned focused CTest 3/3 (event_batch_queue_contract, fusion_tuning_contract, event_timing_contract), actual Python unittest 4/4 (test_scaling_probe). Updated executable SHA256 fb717fe3ea4e0cb3b62139c42f06a028487f3751afc84f379b02d2d93a06c461; unchanged compiled SM70 cubin 3aa893e034490757156bab2d5903ce065b810ee2fd5750df9747faef20f263ca. The eight-second preflight recorded pswpin 4188585->4188595 (+10 pages); job deliberately exited77 before full CTest and GPU experiment. No repeated retry, no relaxation of acceptance gate. Previous 66/67 belongs to older native f824a426a2cf7aca4317a6782efed5e6c538f74a, not current native.

Evidence directory /home/cc/build/hw-r5-r4-o04.szjiV4/v02-timing-validation.qHhXNR:
- build-owned.log cb34e2d1de9f3887551da0bd9ac6dedc487ab654342e5016a5a9f84e5408540c
- build-integrated.log a582ae8b3c51c29b1997187309a58860781bf24a3ecebf45e5238df4fedaab63
- ctest-focused.log 6dede42648ca193aa7f2b4bdb037ab157c31e19dfbbf5b52f6a166f46346a979
- python.log fdf3314e1a01f1dd7cef69975362ec38a5e9500800dae8b9d2cda8a4251b691f
- binary.sha256 dc14ab46706ee6eeed5b57c4d5373db8cdb5bb3d1a7924c129822bdc66fbc5ea
- preflight-swap-before bd6305b5e4e12304d9df5682a93ce7356798fad6f39929ce579acafe3fdb4f5f
- preflight-swap-after 069d254d424f3b0d68921e7a8eab3659cc0648bcc9e90e968cdf641351dfc320

Terminal read-only job job_01M9DC56VM0046WEJ7NYF2EM2J: MemAvailable 61559928 KiB (~58.71 GiB), /swap.img occupied 452644 KiB (~442 MiB), CPU and memory PSI avg10=0, GPU 0 MiB/0%, no compute applications, shared/project locks idle. Media directory still only VID_20251219_081113.mp4 (3.0G); no independent fresh valid source added. No swapoff, sysctl, process termination or deletion. Current blocker is global swap activity despite adequate available memory. Do not continue feature stacking. A temporary, owner-approved system-level swap recycle with immediate restoration of original swap configuration may clear the blocker, subject to fresh memory and workload safety checks; not executed or assumed authorized. Otherwise require a quiet host window. After release, execute existing scaling_probe with current exact binary and native, full tests then matched scaling and tune. No claim of actual 8/15/16 worker performance. 
