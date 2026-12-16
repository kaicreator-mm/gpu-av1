#!/usr/bin/env python3
"""Bounded R9 physical comparison; no CPU fallback counted as GPU evidence."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import statistics
import subprocess
import sys
import time

from run_native_r9 import clean_env, gpu_admission, pinned, ME_SHA, RESIDUAL_SHA


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def require(ok, why):
    if not ok:
        raise ValueError(why)


def run(manifest, output, preflight):
    cfg = json.loads(manifest.read_text())
    files = {}
    for name, item in cfg["files"].items():
        p = Path(item["path"]).resolve(strict=True)
        pinned(p, item["sha256"])
        files[name] = p
    pinned(files["me"], ME_SHA)
    pinned(files["ptx"], RESIDUAL_SHA)
    require(len(cfg["panels"]) == 2, "two nonholdout panels required")
    for panel in cfg["panels"]:
        require(panel["frames"] == 180 and panel["preset"] in (8, 10), "panel parameters")
        require(files[panel["yuv"]].stat().st_size == 180*1920*1080*3//2, "panel extent")
    if preflight:
        print("R9_BENCH PREFLIGHT_OK pinned files=" + str(len(files)))
        return 0
    with contextlib.ExitStack() as stack:
        fds, reason = gpu_admission(stack)
        if fds is None:
            print("R9_BENCH NO_DISPATCH reason=" + reason, flush=True)
            return 42
        output.mkdir(parents=False, exist_ok=False)
        base = clean_env()
        base.update(R9_ME_SHARED_FD=str(fds[0]), R9_ME_PROJECT_FD=str(fds[1]))
        records = []
        def save(status):
            tmp = output/"results.tmp"
            tmp.write_text(json.dumps({"status": status, "manifest": cfg, "records": records}, indent=2)+"\n")
            tmp.replace(output/"results.json")
        def idle():
            p = subprocess.run(["nvidia-smi", "--query-compute-apps=pid", "--format=csv,noheader"],
                               capture_output=True, text=True, timeout=5, check=True)
            require(not p.stdout.strip(), "foreign or retained compute process")
        def child(name, cmd, env):
            idle()
            start = time.monotonic_ns()
            with (output/(name+".log")).open("w") as log:
                subprocess.run([str(x) for x in cmd], env=env, pass_fds=fds,
                               stdout=log, stderr=subprocess.STDOUT, timeout=30, check=True)
            elapsed = (time.monotonic_ns()-start)/1e6
            idle()
            return (output/(name+".log")).read_text(), elapsed
        def kv(line):
            return dict(re.findall(r"(\w+)=(\d+)", line))
        def line(log, prefix):
            matches = [x for x in log.splitlines() if x.startswith(prefix)]
            require(len(matches)==1, "missing/ambiguous "+prefix)
            return matches[0]
        def replay(panel, mode, rep):
            name = f'{panel["name"]}-replay-{rep}-{mode}'
            env = dict(base, R9_RESIDUAL_CTA=str(mode))
            log, wall = child(name, [files["replay"], files[panel["transform"]],
                                      files[panel["quant"]], files["ptx"]], env)
            k = kv(line(log, "RESIDUAL_PROVIDER physical "))
            require(int(k["cta"])==mode and int(k["jobs"])==panel["replay_jobs"]
                    and int(k["terminal"])==0 and int(k["service_us"])>0, "replay proof")
            m = re.fullmatch(r"RESIDUAL_CHAIN_EXACT (\d+)/(\d+) coeffs=(\d+) nonzero=(\d+) zero=(\d+)",
                             line(log, "RESIDUAL_CHAIN_EXACT "))
            require(m and int(m[1])==int(m[2])==panel["replay_jobs"]
                    and int(m[3])==panel["replay_coeffs"], "replay exact coverage")
            records.append(dict(kind="replay", panel=panel["name"], rep=rep, mode=mode,
                                wall_ms=wall, **{k0:int(v) for k0,v in k.items()}))
            save("RUNNING")
        def encode(panel, mode, rep, shadow=False):
            name = f'{panel["name"]}-encode-{rep}-{mode}'+("-shadow" if shadow else "")
            env = clean_env()
            if mode != "native":
                env = dict(base, R9_ME_DEVICE_PHYSICAL_LIMIT="1", R9_ME_DEVICE_PTX=str(files["me"]),
                           R9_RDOQ_CPU_LIB=str(files["lib"]), R9_RDOQ_DEVICE_LIMIT="2048",
                           R9_NATIVE_FALLBACK="1", R9_FUSED_LIVE="1", R9_RESIDUAL_LIVE="1",
                           R9_RESIDUAL_CTA=str(mode), R9_RESIDUAL_DEVICE_PTX=str(files["ptx"]),
                           R9_RDOQ_VERIFY=str(int(shadow)))
            target = output/(name+".ivf")
            log, wall = child(name, [files["svt"], "-i", files[panel["yuv"]], "-b", target,
                                     "-w", "1920", "-h", "1080", "-n", "180", "--fps", "30",
                                     "--preset", panel["preset"], "--crf", "36", "--lp", "2"], env)
            require(digest(target)==cfg["files"][panel["reference"]]["sha256"], "IVF mismatch")
            record = dict(kind="encode", panel=panel["name"], rep=rep, mode=mode, shadow=shadow,
                          wall_ms=wall, frames=180, ivf_sha256=digest(target))
            if mode != "native":
                k = kv(line(log, "R9_RESIDUAL_LIVE "))
                d = kv(line(log, "R9_RESIDUAL_DEVICE "))
                h = line(log, "R9_HME_DEVICE mode=physical ")
                terminal = kv(h)
                require(int(k["selected"])>0 and int(k["selected"])==int(d["jobs"])
                        and int(d["cta"])==mode and int(terminal["terminal"])==0
                        and int(terminal["failed"])==0, "actual physical consumption")
                require(int(k["checked"])==(int(k["selected"]) if shadow else 0), "shadow coverage")
                record.update(native_counts=k, device_counts=d, owner_counts=terminal)
            records.append(record)
            save("RUNNING")
        try:
            # Reversed second order mitigates systematic ordering bias.
            for rep in range(2):
                order = (0,1,2) if rep==0 else (2,1,0)
                for panel in cfg["panels"]:
                    for mode in order:
                        replay(panel, mode, rep)
            # Do not run replacement before all corresponding shadow checks.
            for panel in cfg["panels"]:
                for mode in range(3):
                    encode(panel, mode, 0, True)
            for rep in range(2):
                order = ("native",0,1,2) if rep==0 else (2,1,0,"native")
                for panel in cfg["panels"]:
                    for mode in order:
                        encode(panel, mode, rep)
            summary = {}
            for mode in range(3):
                ratio = []
                for panel in cfg["panels"]:
                    for rep in range(2):
                        rows = [r for r in records if r["kind"]=="encode" and not r["shadow"]
                                and r["panel"]==panel["name"] and r["rep"]==rep]
                        a = next(r for r in rows if r["mode"]=="native")
                        b = next(r for r in rows if r["mode"]==mode)
                        ratio.append(a["wall_ms"]/b["wall_ms"])
                summary[str(mode)] = {"paired_throughput_ratios":ratio, "median_ratio":statistics.median(ratio)}
            (output/"summary.json").write_text(json.dumps(summary, indent=2)+"\n")
            save("COMPLETE_DIAGNOSTIC")
        except BaseException:
            save("INCOMPLETE")
            raise
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--manifest", required=True, type=Path)
    ap.add_argument("--output", required=True, type=Path)
    ap.add_argument("--preflight", action="store_true")
    a = ap.parse_args()
    try:
        sys.exit(run(a.manifest, a.output, a.preflight))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as e:
        print("R9_BENCH ERROR " + str(e), file=sys.stderr)
        sys.exit(2)
