# F05 clean build evidence and recovery

Status: cumulative acceptance pending. No fresh F05 build PASS claimed.

## Actual attempts
- job_01M9TM6D9200HZ3BJD76SVD4FS: timed_out, rc143, 180-second bound; only directory marker /home/cc/build/hw-r5-r8/F05/clean-host.x4o6f3 returned. Build-stage cause and remote process state unknown.
- job_01M9TN44QG009YAAR03W2EPD7F and job_01M9TN4WHQ006673ZZXRFMKSKH: read-only inspection failed at SSH banner exchange. No further dispatch; preserve partial logs, do not assume GPU busy or idle, and do not duplicate a potentially active remote build.

## Exact inherited build evidence
Direct GitHub compare 19b06e1c09368f4c7dbac4fdcd144df5a683b6b0...4c4c8f03628ab7d3517ac028136b524757fb1540: 6 ahead, 0 behind, four added paths only: native/tests/codec-av1/r8/F04/engineering_fault_real.cpp, research/hw_r5/r8/F04/ENGINEERING_INTEGRATION_RECEIPT.json, research/hw_r5/r8/F04/engineering_integration_panel.py, research/hw_r5/r8/F05/ENGINEERING_HANDOFF.md. No codec production source, generated assets, CLI CMake or existing contract changes. F04 additional fault executable was built and physically exercised in accepted F04; documentation-only F05 does not alter build inputs.

Archived jobs directly reread, terminal rc0, untruncated:
- job_01M9TEKK8K00XSDT0XSZY6PXQS: fresh build directory, 13 source payload blobs verified, actual 6/6 CTest, CLI help; executable SHA256 67b24616177648e8ca92bf680dc66ebcb756d7ef50bbdf062079b26640140a62; source payload manifest d79a041b13d249e102a653494ee34c0d63b2bdaa7b44d2346c0cdec51ad29cad.
- job_01M9TEZ7AP001KSQA8XW9DTWV2: 12/12 actual Q state/domain contracts and invalid Q fail-closed.
- job_01M9THJ02K008ZXNZX9A9JR6F1: 7/7 package checksums, private library resolution, CLI help, relocated two-frame CPU exact IVF/recon. Manifest 4c16afd491e20a7ed36f6225ca11f82bd23c1e8df677125a34fddbef6f14df50.

## Disposition
Recommend final reviewer evaluate whether unchanged exact build inputs, historical actual clean build, separately compiled F04 fault test and actual relocated CLI satisfy the existing exact-current clean build/test requirement without a redundant physical-host rebuild. This is evidence reuse, not a new clean build claim or a change of the acceptance gate. If insufficient, HOLD only that requirement; inspect original partial build logs and process state on reconnect before a bounded CPU-only recovery. No GPU rerun, new performance work, formal matrix, holdout or distribution. Ledger remains 11/12 pending actual acceptance and integration. Historical cubin reproduction negative and competitive quality obligations unchanged.
