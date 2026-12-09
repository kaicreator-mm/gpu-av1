# V02 actual independent GOP concurrency diagnostic — 2026-12-09

Scoped process-level diagnostic PASS; shared-context multi-GOP admission/async execution and full V02 qualification HOLD. Native unchanged 5a73f839f407c3f9a21c829d5648a4a4770f6fe9, source ff1c35fc45b0a7e6847c644dba12369143aadf47, prior evidence 39175f7811ac00a433f3baf917a612c6382631be. No new native source or default promotion.

Actual V100 cc job job_01M9CY743G00483RN3TA3AH1S6, exit 0. Evidence /home/cc/build/hw-r5-r4-o04.szjiV4/v02-gop-concurrency-qualified.5VBsPI; summary SHA256 4ccd016cf72074ad89aa1dc6a121735f88f0612d184e06f67361438550e9396a; samples 99532576aea6a27c0de6cc3b9a62a22fb5aef5ac5756f7769502d7dda626886d; binary manifest 326a7e19460320539ba69712171e7187888ccaae24923973f9c7519d50ec329b. Qualified real-HD source hash checked, two frames differ, four repeated independent GOP inputs (not four distinct content samples). Three rotated repetitions, 4 GOPs per arm. Every GOP output same-strategy exact for IVF, visible recon, I/P ledgers/proposals/tiles; first result for each GOP ID also matches prior qualified IVF/recon. Eight fresh libaom/dav1d decoder comparisons. Swap unchanged, terminal GPU 0 MiB/0%, no compute apps. CPU affinity one core per GOP ID (0-3). Wall interval includes process startup, writing and hashing, excludes source preparation and decoder verification. Monitoring 100ms nominal plus nvidia-smi overhead; sampled maxima not full occupancy or exact peak.

| Workers | median seconds | fps | sampled peak VRAM MiB | max sampled utilization |
|---|---:|---:|---:|---:|
|1|2.327417|3.4373|327|62%|
|2|1.303401|6.1378|651|69%|
|4|0.829820|9.6406|1299|81%|

4 vs 1 speedup 2.805x. Separate CUDA contexts; no same-context stream overlap proof, no MPS assumption, no generic executor implementation, no long-video/quality claim. Recommend contextual shared credits, bounded independent GOP owners and streams under a single session, not a hardcoded four-GOP optimum. Retain serial path. Source strategy remains exact; changed-strategy formal freeze pending.

## Retained negative result

Initial job job_01M9CY56S2000NM58ZQ0Y59HJX exit0, evidence /home/cc/build/hw-r5-r4-o04.szjiV4/v02-gop-concurrency.4J9noN. Attempted fresh eight-frame extraction from original media, ffmpeg emitted extensive input AV1/AAC parse errors, all four GOP output hashes identical. Reject for content-diversity qualification and do not use its throughput as primary evidence. Summary 7981f2600f299a480813f63a6b8e1ad2b912644e6e171cedbf1ee6810618e3f5; corrected run used already qualified input. No assertion that current input media has been repaired.

## Actual corrected run summary

```json
{
  "results": [
    {
      "workers": 1,
      "repeat": 0,
      "seconds": 2.470596717001172,
      "fps": 3.238084121519621,
      "peak_sample_mib": 327,
      "util_sample_max": 18,
      "samples": 21
    },
    {
      "workers": 2,
      "repeat": 0,
      "seconds": 1.3015348129993072,
      "fps": 6.1465893344523685,
      "peak_sample_mib": 651,
      "util_sample_max": 42,
      "samples": 12
    },
    {
      "workers": 4,
      "repeat": 0,
      "seconds": 0.8298199499986367,
      "fps": 9.640645540051361,
      "peak_sample_mib": 1299,
      "util_sample_max": 75,
      "samples": 7
    },
    {
      "workers": 2,
      "repeat": 1,
      "seconds": 1.3034012749994872,
      "fps": 6.137787459202192,
      "peak_sample_mib": 651,
      "util_sample_max": 69,
      "samples": 12
    },
    {
      "workers": 4,
      "repeat": 1,
      "seconds": 0.8420973419997608,
      "fps": 9.500089361405765,
      "peak_sample_mib": 1299,
      "util_sample_max": 81,
      "samples": 7
    },
    {
      "workers": 1,
      "repeat": 1,
      "seconds": 2.323050063001574,
      "fps": 3.4437484268691714,
      "peak_sample_mib": 327,
      "util_sample_max": 62,
      "samples": 20
    },
    {
      "workers": 4,
      "repeat": 2,
      "seconds": 0.8285512349975761,
      "fps": 9.655407731090285,
      "peak_sample_mib": 1299,
      "util_sample_max": 79,
      "samples": 7
    },
    {
      "workers": 1,
      "repeat": 2,
      "seconds": 2.3274171270022634,
      "fps": 3.4372867274995436,
      "peak_sample_mib": 327,
      "util_sample_max": 49,
      "samples": 20
    },
    {
      "workers": 2,
      "repeat": 2,
      "seconds": 1.3156718840036774,
      "fps": 6.080543406959086,
      "peak_sample_mib": 651,
      "util_sample_max": 40,
      "samples": 11
    }
  ],
  "median_seconds": {
    "1": 2.3274171270022634,
    "2": 1.3034012749994872,
    "4": 0.8298199499986367
  },
  "exact_gops": 36,
  "fresh_dual_decodes": 8,
  "input_sha256": "8af359922a8cf3c0f16b9a19a08ae1d3a1bfaf99204b7214ccb8f4b537cedb6d",
  "gop_hashes": {
    "0": {
      "ivf": "37b7474216140846eb6bd05680433540c7f3edcab33e79ac6cb1ba2d93c68810",
      "yuv": "7e20307ce2a3fb0e49bd5d924e9e6afc6a57cf4d5ce66d9c2649312e6463e906",
      "ledger": "6a5c9159fcf511119b8ac181503ca664659f614cd3a448b1b064ed7d4e258de4",
      "proposals": "7dd2be9a64e5bf1466df83a4d1a45167b4c45a2b865d1217632aa818335ba55e",
      "tile": "9d4ec01b804aeca988f4cd99ba5fbbb6d158d67890ee17c64192967540b1b505",
      "key.ledger": "fc5d77d7278e6799a69c0eb1930ec9c51f2812db0eb44b35a345ce1a28e75203",
      "key.proposals": "7f68f825255b236c975a37d63a51449aae1a011c13dd4109c60be4a84b5572e7",
      "key.tile": "a1b8650879ab42a414fb2b057a23c4e238ef3a639df444b57770d6286af12eea"
    },
    "1": {
      "ivf": "37b7474216140846eb6bd05680433540c7f3edcab33e79ac6cb1ba2d93c68810",
      "yuv": "7e20307ce2a3fb0e49bd5d924e9e6afc6a57cf4d5ce66d9c2649312e6463e906",
      "ledger": "6a5c9159fcf511119b8ac181503ca664659f614cd3a448b1b064ed7d4e258de4",
      "proposals": "7dd2be9a64e5bf1466df83a4d1a45167b4c45a2b865d1217632aa818335ba55e",
      "tile": "9d4ec01b804aeca988f4cd99ba5fbbb6d158d67890ee17c64192967540b1b505",
      "key.ledger": "fc5d77d7278e6799a69c0eb1930ec9c51f2812db0eb44b35a345ce1a28e75203",
      "key.proposals": "7f68f825255b236c975a37d63a51449aae1a011c13dd4109c60be4a84b5572e7",
      "key.tile": "a1b8650879ab42a414fb2b057a23c4e238ef3a639df444b57770d6286af12eea"
    },
    "2": {
      "ivf": "37b7474216140846eb6bd05680433540c7f3edcab33e79ac6cb1ba2d93c68810",
      "yuv": "7e20307ce2a3fb0e49bd5d924e9e6afc6a57cf4d5ce66d9c2649312e6463e906",
      "ledger": "6a5c9159fcf511119b8ac181503ca664659f614cd3a448b1b064ed7d4e258de4",
      "proposals": "7dd2be9a64e5bf1466df83a4d1a45167b4c45a2b865d1217632aa818335ba55e",
      "tile": "9d4ec01b804aeca988f4cd99ba5fbbb6d158d67890ee17c64192967540b1b505",
      "key.ledger": "fc5d77d7278e6799a69c0eb1930ec9c51f2812db0eb44b35a345ce1a28e75203",
      "key.proposals": "7f68f825255b236c975a37d63a51449aae1a011c13dd4109c60be4a84b5572e7",
      "key.tile": "a1b8650879ab42a414fb2b057a23c4e238ef3a639df444b57770d6286af12eea"
    },
    "3": {
      "ivf": "37b7474216140846eb6bd05680433540c7f3edcab33e79ac6cb1ba2d93c68810",
      "yuv": "7e20307ce2a3fb0e49bd5d924e9e6afc6a57cf4d5ce66d9c2649312e6463e906",
      "ledger": "6a5c9159fcf511119b8ac181503ca664659f614cd3a448b1b064ed7d4e258de4",
      "proposals": "7dd2be9a64e5bf1466df83a4d1a45167b4c45a2b865d1217632aa818335ba55e",
      "tile": "9d4ec01b804aeca988f4cd99ba5fbbb6d158d67890ee17c64192967540b1b505",
      "key.ledger": "fc5d77d7278e6799a69c0eb1930ec9c51f2812db0eb44b35a345ce1a28e75203",
      "key.proposals": "7f68f825255b236c975a37d63a51449aae1a011c13dd4109c60be4a84b5572e7",
      "key.tile": "a1b8650879ab42a414fb2b057a23c4e238ef3a639df444b57770d6286af12eea"
    }
  },
  "scope": "independent process/context diagnostic; four repetitions of previously qualified real-HD frame pair, not distinct content; elapsed includes output hashing; source extraction and decoder verification excluded"
}
```

## Exact executed diagnostic command (readback)

```bash
ssh -p 22022 -o BatchMode=yes -o StrictHostKeyChecking=yes -o ConnectTimeout=8 cc@localhost 'bash -s' <<'REMOTE'
set -euo pipefail
test "$(hostname -s)" = cc
exec 8>/home/cc/.cache/v100-shared-lease/lease.lock
flock -n 8 || exit 77
exec 9>/home/cc/build/gpu-av1-physical.lock
flock -n 9 || exit 77
test -z "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits)"
D=/home/cc/build/hw-r5-r4-o04.szjiV4
cd "$D"
test "$(git rev-parse "$(git write-tree):native")" = 5a73f839f407c3f9a21c829d5648a4a4770f6fe9
test -z "$(git diff --name-only -- native)"
awk '/MemAvailable:/{if($2<8*1024*1024+4*1024*1024)exit 1}' /proc/meminfo
R=$(mktemp -d "$D/v02-gop-concurrency-qualified.XXXXXX")
echo EVIDENCE=$R
export R D
grep -E 'pswpin|pswpout' /proc/vmstat > "$R/swap-before.txt"
export ALG=/home/cc/build/hw-r4-e02.pevGAw/pinned-native.so
export CUBIN="$D/v02-intra-validation.jvXk70/intra.cubin"
export BIN="$D/v01-slice3.zbO4A5/owned/ip_resident_numeric_real"
sha256sum "$ALG" "$CUBIN" "$BIN" > "$R/binary.sha256"
P="$D/v01-slice1-affinity.fRxS6W"
export P
printf '50e9be7636f2f59050185734edd8f7d1eeee9d0c7810e5a6e70fada2826b962d  %s\n' "$P/real-hd-source.yuv" | sha256sum -c
for i in 0 1 2 3; do cat "$P/real-hd-source.yuv"; done > "$R/source.yuv"
python3 - <<'PY'
import os, pathlib, subprocess as sp, time, json, hashlib, concurrent.futures as cf, statistics, threading
r=pathlib.Path(os.environ['R']); frame=1920*1080*3//2
data=(r/'source.yuv').read_bytes(); assert len(data)==8*frame
print('QUALIFIED_FRAME_PAIR_DISTINCT',data[:frame]!=data[frame:2*frame],flush=True)
for i in range(4): (r/f'gop{i}.yuv').write_bytes(data[i*2*frame:(i+1)*2*frame])
def sha(p):
    with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def run(arm,rep,i):
    prefix=r/f'a{arm}-r{rep}-g{i}'
    cmd=['taskset','-c',str(i),os.environ['BIN'],os.environ['ALG'],str(r/f'gop{i}.yuv'),'1920','1080',str(prefix),os.environ['CUBIN'],'intra-shared']
    with open(str(prefix)+'.jsonl','w') as out,open(str(prefix)+'.err','w') as err:
        sp.run(cmd,stdout=out,stderr=err,check=True,timeout=45)
    exts=['ivf','yuv','ledger','proposals','tile','key.ledger','key.proposals','key.tile']
    hashes={e:sha(str(prefix)+'.'+e if not e.startswith('key.') else str(prefix)+'-'+e) for e in exts}
    return i,hashes
base={}; results=[]; samples=[]
for rep,order in enumerate(((1,2,4),(2,4,1),(4,1,2))):
    for arm in order:
        stop=threading.Event(); raw=[]
        def monitor():
            while not stop.is_set():
                try:
                    s=sp.check_output(['nvidia-smi','--query-gpu=memory.used,utilization.gpu','--format=csv,noheader,nounits'],text=True,timeout=3).strip()
                    m,u=map(int,s.split(','));raw.append((m,u))
                except Exception:pass
                stop.wait(.1)
        t=threading.Thread(target=monitor);t.start()
        start=time.perf_counter()
        try:
            with cf.ThreadPoolExecutor(max_workers=arm) as pool:
                vals=list(pool.map(lambda i:run(arm,rep,i),range(4)))
        finally:
            elapsed=time.perf_counter()-start;stop.set();t.join()
        for i,h in vals:
            if i in base:assert base[i]==h,(arm,rep,i)
            else:
                p=pathlib.Path(os.environ['P']); assert h['ivf']==sha(p/'real-hd-session.ivf') and h['yuv']==sha(p/'real-hd-session.yuv')
                base[i]=h
        row=dict(workers=arm,repeat=rep,seconds=elapsed,fps=8/elapsed,peak_sample_mib=max((x[0] for x in raw),default=None),util_sample_max=max((x[1] for x in raw),default=None),samples=len(raw))
        samples.append(dict(workers=arm,repeat=rep,samples=raw));results.append(row);print(json.dumps(row),flush=True)
for i in range(4):
    prefix=r/f'a4-r0-g{i}'
    for dec in ('libaom-av1','libdav1d'):
        decoded=r/f'decoded-{i}-{dec}.yuv'
        sp.run(['ffmpeg','-nostdin','-hide_banner','-loglevel','error','-threads','1','-c:v',dec,'-i',str(prefix)+'.ivf','-pix_fmt','yuv420p','-f','rawvideo',str(decoded)],check=True)
        assert sha(decoded)==base[i]['yuv'];decoded.unlink()
summary={'results':results,'median_seconds':{a:statistics.median(x['seconds'] for x in results if x['workers']==a) for a in (1,2,4)},'exact_gops':36,'fresh_dual_decodes':8,'input_sha256':sha(r/'source.yuv'),'gop_hashes':base,'scope':'independent process/context diagnostic; four repetitions of previously qualified real-HD frame pair, not distinct content; elapsed includes output hashing; source extraction and decoder verification excluded'}
(r/'summary.json').write_text(json.dumps(summary,indent=2));(r/'samples.json').write_text(json.dumps(samples))
print('SUMMARY',json.dumps(summary),flush=True)
PY
grep -E 'pswpin|pswpout' /proc/vmstat > "$R/swap-after.txt"
diff "$R/swap-before.txt" "$R/swap-after.txt"
test -z "$(nvidia-smi --query-compute-apps=pid --format=csv,noheader,nounits)"
nvidia-smi --query-gpu=memory.used,utilization.gpu --format=csv,noheader,nounits
sha256sum "$R/summary.json" "$R/samples.json" "$R/binary.sha256"
REMOTE
```
