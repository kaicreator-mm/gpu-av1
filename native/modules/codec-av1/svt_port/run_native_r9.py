#!/usr/bin/env python3
"""R9 bounded native SVT CLI launcher. Native is the default; GPU is opt-in.
A busy/unavailable GPU is a pre-dispatch native fallback, never a retry of
a failed encode. No experimental performance/adoption claim is implied.
"""
import argparse
import contextlib
import fcntl
import hashlib
import os
from pathlib import Path
import stat
import subprocess
import sys

ME_SHA = "2df64bb0ab20e902e7e22ab4cb086b92c8b7c04f834c9093e40471b14fd3ef2e"
RESIDUAL_SHA = "a2fb7f7063d04692a72a448fd7419ed4e2b531edfdec58b24410e09ef82558d7"
LEASES = ("/home/cc/.cache/v100-shared-lease/lease.lock",
          "/home/cc/build/gpu-av1-physical.lock")


def pinned(path, expected):
    with path.open("rb") as f:
        if hashlib.file_digest(f, "sha256").hexdigest() != expected:
            raise ValueError(f"PTX identity mismatch: {path}")


def gpu_admission(stack):
    # Do not create a private replacement lock or wait for an occupied GPU.
    fds = []
    for path in LEASES:
        try:
            fd = os.open(path, os.O_RDWR | os.O_NOFOLLOW | os.O_CLOEXEC)
        except OSError:
            return None, "LEASE_UNAVAILABLE"
        stack.callback(os.close, fd)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return None, "LEASE_BUSY"
        except OSError:
            return None, "LEASE_UNAVAILABLE"
        a, b = os.fstat(fd), os.stat(path, follow_symlinks=False)
        if not stat.S_ISREG(a.st_mode) or (a.st_dev, a.st_ino) != (b.st_dev, b.st_ino):
            return None, "LEASE_IDENTITY"
        fds.append(fd)
    try:
        probe = subprocess.run(
            ["nvidia-smi", "--query-compute-apps=pid", "--format=csv,noheader"],
            capture_output=True, text=True, timeout=5, check=True)
    except (OSError, subprocess.SubprocessError):
        return None, "GPU_PROBE_UNAVAILABLE"
    if probe.stdout.strip():
        return None, "GPU_BUSY"
    return tuple(fds), "ADMITTED"


def clean_env():
    # Prevent stale diagnostic flags, fake drivers and LD preload from
    # contaminating a native baseline or a real physical run.
    return {k: v for k, v in os.environ.items()
            if not k.startswith(("R9_", "R8_SVT_"))
            and k not in ("LD_LIBRARY_PATH", "LD_PRELOAD", "LD_AUDIT")}


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--svt", required=True, type=Path)
    ap.add_argument("--route", choices=("native", "residual"), default="native")
    ap.add_argument("--device-lib", type=Path)
    ap.add_argument("--me-ptx", type=Path)
    ap.add_argument("--residual-ptx", type=Path)
    ap.add_argument("--cta", choices=(0, 1, 2), type=int, default=0)
    ap.add_argument("--limit", type=int, default=2048, choices=range(1, 4097), metavar="1..4096")
    ap.add_argument("--shadow", action="store_true")
    ap.add_argument("svt_args", nargs=argparse.REMAINDER)
    args = ap.parse_args()
    tail = args.svt_args[1:] if args.svt_args[:1] == ["--"] else args.svt_args
    if not tail:
        ap.error("SVT arguments required after --")
    app = args.svt.resolve(strict=True)
    env = clean_env()
    cmd = [str(app), *tail]
    if args.route == "native":
        print("R9_ROUTE requested=native effective=native reason=DEFAULT", file=sys.stderr, flush=True)
        return subprocess.run(cmd, env=env).returncode
    if not all((args.device_lib, args.me_ptx, args.residual_ptx)):
        ap.error("residual route requires --device-lib, --me-ptx and --residual-ptx")
    lib, me, residual = (v.resolve(strict=True) for v in (args.device_lib, args.me_ptx, args.residual_ptx))
    pinned(me, ME_SHA)
    pinned(residual, RESIDUAL_SHA)
    with contextlib.ExitStack() as stack:
        fds, reason = gpu_admission(stack)
        if fds is not None:
            env.update(R9_ME_DEVICE_PHYSICAL_LIMIT="1", R9_ME_DEVICE_PTX=str(me),
                       R9_ME_SHARED_FD=str(fds[0]), R9_ME_PROJECT_FD=str(fds[1]),
                       R9_RDOQ_CPU_LIB=str(lib), R9_RDOQ_DEVICE_LIMIT=str(args.limit),
                       R9_NATIVE_FALLBACK="1", R9_FUSED_LIVE="1", R9_RESIDUAL_LIVE="1",
                       R9_RESIDUAL_DEVICE_PTX=str(residual), R9_RESIDUAL_CTA=str(args.cta),
                       R9_RDOQ_VERIFY=str(int(args.shadow)))
            print(f"R9_ROUTE requested=residual effective=residual reason={reason} cta={args.cta}",
                  file=sys.stderr, flush=True)
            return subprocess.run(cmd, env=env, pass_fds=fds).returncode
    # The ExitStack released any partial admission before native execution.
    print(f"R9_ROUTE requested=residual effective=native reason={reason}", file=sys.stderr, flush=True)
    return subprocess.run(cmd, env=env).returncode


if __name__ == "__main__":
    try:
        rc = main()
        sys.exit(rc if rc >= 0 else 128 - rc)
    except (OSError, ValueError) as exc:
        print(f"R9_ROUTE error={exc}", file=sys.stderr)
        sys.exit(2)
