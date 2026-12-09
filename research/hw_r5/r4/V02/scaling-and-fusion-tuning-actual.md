# V02 actual 4–16 worker scaling and 16-worker fusion tuning

Scope: owner-authorized incidental Swap-in diagnostic, not production acceptance. Tested source 1896daf6fc4313183a4a27d728c40f93b962c3fd, tree 29d19042385172d4f87d0e8b8f363a1d6a327fe5, native 78632b9c35ddaaeec60bb77c71e555a807325fad. Evidence /home/cc/build/hw-r5-r4-o04.szjiV4/v02-scale-final.ovHI3H. Binary e1879a028814d1963586f24d2fef9c907f6b1caa6da9b7d5ff143bb02acbe068; unchanged SM70 cubin 3aa893e034490757156bab2d5903ce065b810ee2fd5750df9747faef20f263ca. Same qualified real HD pair repeated, fixed Q208/DC/GLOBALMV two-frame GOP; 32 GOPs / 64 frames per run, 2 rotated repetitions, no source diversity or changed encoding strategy admission. All cases use shared loader, SMT enabled only above eight physical cores. Actual GPU throughput interval GROUP wall time includes setup/encoding/output/group publication, excludes external verification.

Owner instruction: incidental swap-in ignored for diagnostic. a76cd42 adds explicit opt-in, still rejects swap-out/pressure/other failure. e8a3bb3 adds separate exact-source DMA count witness for ambiguous composite assertion; no shared scheduler source modification. 1896daf separates codec count assertions and per-GOP swap observations, explicit opt-in only for nonfault event/resident group modes. Defaults strict. No system config changes. Actual preliminary job job_01M9DCNH6Y001TRWWQ28DMK1AD owned 68/68, integrated 56/58 (compound DMA and swap quiet), stopped. job_01M9DCV6YR0022YRE8SP13B20D reached actual GPU; stopped on compound native chain counts including swap_quiet. 4-worker partial staging not published; event receipts 2048 requests/1244 groups/2048 complete, no event failures. Subsequent explicit per-GOP separation preserved all numerical assertions. Separate DMA witness path not exercised in final successful arms; do not claim physical witness pass. Final both CMake builds PASS, five Python unittest groups PASS. Current native exact tree and binary verified.

Actual scale job job_01M9DCZ8KH00HDNAT5XV53XMKD exit0, eight runs/256 GOP, every eight-file GOP identical to qualified reference, first group of 64 frames dual decode exact. Original owned CTest 67/68 (mixed_frontier_host swap quiet only), integrated 58/58. Preflight swap delta [8,0], regression [18,0], experiment total [31,0], 67 GOPs observed concurrent global page-in (not independent page counts). No waived non-swap failure.

| Workers | FPS run1 | FPS run2 | median FPS | median physical launches | collect us/group | slot wait us/group | submit us/group | observed proof wait us/group |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|4|16.5357|15.8488|16.1923|16804.5|123.096|0.368|23.754|180.671|
|8|28.8274|26.8975|27.8624|12549.5|120.921|2.421|30.034|190.080|
|15|29.3613|29.4402|29.4008|12382.5|121.566|5.686|40.068|195.684|
|16|33.8880|34.8449|34.3664|11542|126.180|4.823|46.360|201.346|

Actual tune job job_01M9DD2CZ300SSMSKAANPNP132 exit0, twelve runs/384 GOP, all eight-file hashes exact, first group dual decoder exact. Owned 68/68, integrated 57/58 (mixed_frontier_host swap quiet only), preflight [5,0], regression [8,0], total experiment [36,0], 105 GOPs observed concurrent global page-in. 16 workers, two repetitions per arm.

| Wait us | Depth | Width | median FPS | median launches | collect us/group | slot wait us/group | submit us/group | observed proof wait us/group |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
|100|2|16|34.9558|10949|125.284|4.987|44.782|204.481|
|0|2|16|35.9779|18565|16.911|26.519|37.358|174.361|
|250|2|16|34.3092|7961.5|266.277|0.463|54.266|229.307|
|100|1|16|34.4745|10600|159.515|96.401|45.484|201.132|
|100|4|16|35.1835|11347|125.964|0.188|45.170|205.411|
|100|2|8|34.9645|10984|125.322|5.041|45.390|202.494|

Best individual FPS 36.0206 (0 us). 0 us highest observed median (+2.92% vs matched tune baseline, +69.56% launches), 250 us fewer launches (-27.28%, -1.85% median FPS), four slots cut slot wait but modest throughput effect (+0.65%); half width near unchanged. Only two repetitions and repeated content; no universal winner. Group-weighted host-observed times overlap and are not SM occupancy or CUDA kernel execution time. Need broader source and GPU trace, compute-stage bottleneck investigation, then adaptive policy evidence. No default promotion.

20 total measured runs, 640 GOPs / 1280 frames, 5120 GOP file hash comparisons, two fresh ordered 64-frame dual-decoder witnesses (four decoder runs). Terminal GPU 0 MiB/0%, both leases idle, disk 305G free. No other tasks stopped. Final strict cumulative regression still HOLD: swap quiet failures preserved, not relabeled green. R4 13/16 formal, V02 active. Last previously fully green native a6fe5a8e7caa249ad8d6510eaccd5335aa6f9238. 

Evidence SHA256:
scale/plan.json 7b446dc6d58d40fdbb934665df3f468595bb117705dd0ef4846499a6bcd6dd5c
scale/observations.json 5ecadb39e56d19a1a75c9a8d4c4144fc5e6b6bbce05268b5240a8326e8ca5a57
scale/summary.json adfe44f280f3921bfcdf370132685d11728daf7dcb16f4dba5f0c1a70aef66c0
tune16/plan.json 63666e39c9dc101d83bb2ac6d941d99b8f0f696ea70fdc3e1040556be1a619f7
tune16/observations.json bf9cc46bb3ece57b24abe0013ab2e196e5cd9da0dd3cbe71f48837c914610cd5
tune16/summary.json ad8eec02139b15cb3360ff09879c1a876faf9e202daff4df162d783714f44584
