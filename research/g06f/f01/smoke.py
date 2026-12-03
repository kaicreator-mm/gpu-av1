#!/usr/bin/env python3
import argparse
import hashlib
import json
from pathlib import Path

from ac_wire import encode


def digest(data):
    return hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("input", type=Path)
    parser.add_argument("--prefix", type=Path, required=True)
    args = parser.parse_args()
    raw = args.input.read_bytes()
    ivf, recon, ledger = encode(raw)
    prefix = args.prefix
    prefix.parent.mkdir(parents=True, exist_ok=True)
    ivf_path = prefix.with_suffix(".ivf")
    recon_path = prefix.with_suffix(".recon.yuv")
    ledger_path = prefix.with_suffix(".ledger.json")
    ivf_path.write_bytes(ivf)
    recon_path.write_bytes(recon)
    summary = {
        "schema": "gpu-av1-g06f-f01-smoke-v1",
        "input": str(args.input),
        "input_sha256": digest(raw),
        "ivf": str(ivf_path),
        "ivf_sha256": digest(ivf),
        "ivf_bytes": len(ivf),
        "reconstruction": str(recon_path),
        "reconstruction_sha256": digest(recon),
        "reconstruction_bytes": len(recon),
        "frames": ledger["frames"],
        "level": ledger["level"],
        "cdf_table_sha256": ledger["cdf_table_sha256"],
    }
    ledger_path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": "INTERNAL_SMOKE_PASS",
        "ivf_bytes": len(ivf),
        "reconstruction_bytes": len(recon),
        "ledger": str(ledger_path),
        "ledger_sha256": digest(ledger_path.read_bytes()),
    }, sort_keys=True))


if __name__ == "__main__":
    main()
