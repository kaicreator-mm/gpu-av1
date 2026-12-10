"""B00 commitment-only preflight; never opens holdout media or approves custody."""
import hashlib
import json
import re

FIELDS = frozenset(("family", "source_sha256", "normalized_sha256"))
DIGEST = re.compile(r"[0-9a-f]{64}")
FAMILY = re.compile(r"[a-z0-9][a-z0-9_-]{0,127}")

def require(ok, why):
    if not ok:
        raise ValueError(why)

def validate_commitments(tuning, holdout):
    """Return a structural receipt, not independent custody or protocol approval."""
    require(isinstance(tuning, list) and isinstance(holdout, list), "lists required")
    require(len(tuning) >= 2 and len(holdout) >= 2, "minimum two distinct families")
    seen_family, seen_hash = set(), set()
    for role, rows in (("tuning", tuning), ("holdout", holdout)):
        for row in rows:
            require(isinstance(row, dict), "row object")
            require(FIELDS <= row.keys(), "commitment fields missing")
            if role == "holdout":
                require(row.keys() == FIELDS, "holdout fields not allowlisted")
            family = row["family"]
            require(isinstance(family, str) and FAMILY.fullmatch(family), "invalid family token")
            require(family not in seen_family, "duplicate or overlapping family")
            seen_family.add(family)
            hashes = set()
            for key in ("source_sha256", "normalized_sha256"):
                value = row[key]
                require(isinstance(value, str) and DIGEST.fullmatch(value)
                        and value != "0" * 64, "invalid commitment digest")
                hashes.add(value)
            require(not (hashes & seen_hash), "duplicate or overlapping digest")
            seen_hash.update(hashes)
    canonical = json.dumps(sorted(holdout, key=lambda r: r["family"]),
                           sort_keys=True, separators=(",", ":")).encode()
    return {"status": "STRUCTURAL_PREFLIGHT_ONLY",
            "tuning_families": len(tuning), "holdout_families": len(holdout),
            "commitments_sha256": hashlib.sha256(canonical).hexdigest(),
            "independent_custody_verified": False, "protocol_approved": False}

def self_test(tuning):
    # Synthetic commitment-only controls. No real holdout data is read.
    def row(i):
        return {"family": f"fixture-{i}", "source_sha256": hashlib.sha256(f"s{i}".encode()).hexdigest(),
                "normalized_sha256": hashlib.sha256(f"n{i}".encode()).hexdigest()}
    a, b = row(1), row(2)
    good = validate_commitments(tuning, [a, b])
    assert good == validate_commitments(tuning, [b, a])
    assert not good["independent_custody_verified"] and not good["protocol_approved"]
    bad = [[a], [a, a], [dict(a, family=tuning[0]["family"]), b],
           [dict(a, source_sha256=tuning[0]["normalized_sha256"]), b],
           [a, dict(b, normalized_sha256=a["source_sha256"])],
           [dict(a, path="/private"), b], [dict(a, url="https://example.com"), b],
           [dict(a, metadata={"path": "private"}), b],
           [dict(a, family="../private"), b], [dict(a, source_sha256="0"*64), b],
           [dict(a, source_sha256=None), b], [{"family": "missing"}, b]]
    for case in bad:
        try:
            validate_commitments(tuning, case)
        except ValueError:
            continue
        raise AssertionError("invalid commitment accepted")
    return len(bad) + 3

if __name__ == "__main__":
    import pathlib
    import sys
    require(len(sys.argv) == 3 and sys.argv[1] == "--self-test", "usage: --self-test tuning-manifest.json")
    manifest = json.loads(pathlib.Path(sys.argv[2]).read_text())
    print("HOLDOUT_GATE_SELF_TEST_PASS", self_test(manifest["families"]))
