"""Read-only task-oriented experience retrieval; no runtime dispatch authority."""
import argparse
import json
import re
from pathlib import Path

STATES = {"VALIDATED", "LIMITED", "NEGATIVE", "UNVERIFIED"}
DOMAINS = {"hardware", "algorithms", "scheduling", "memory", "benchmarks"}
TASKS = {"C01", "C02", "C03", "D01", "D02", "D03", "D04", "E01", "E02"}
INDEX = Path(__file__).with_name("INDEX.json")


def check(ok, message):
    if not ok:
        raise ValueError(message)


def load(path=INDEX):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    check(data["schema"] == "gpu-av1.experience.v1" and data["id"] == "HW-R5-R7-EXP01"
          and data["authority"] == "ADVISORY_ONLY" and data["formal_authority"] is False
          and data["default_promotion"] is False, "experience authority")
    check(re.fullmatch(r"[0-9a-f]{40}", data["base"]) is not None, "base commit")
    sources = data["sources"]
    for key, ref in sources.items():
        check(bool(key) and set(ref) == {"ref", "path", "blob"}
              and all(re.fullmatch(r"[0-9a-f]{40}", ref[k]) for k in ("ref", "blob"))
              and not Path(ref["path"]).is_absolute() and ".." not in Path(ref["path"]).parts,
              "source pin")
    rules = data["rules"]
    check(bool(rules) and len({r["id"] for r in rules}) == len(rules), "unique rules")
    for rule in rules:
        check(rule["state"] in STATES and rule["domain"] in DOMAINS
              and bool(rule["tasks"]) and set(rule["tasks"]) <= TASKS
              and bool(rule["sources"]) and set(rule["sources"]) <= sources.keys()
              and all(isinstance(rule[k], str) and rule[k] for k in
                      ("id", "evidence_kind", "scope", "observation", "rule", "limits"))
              and isinstance(rule["metrics"], dict), "rule contract")
    check(set().union(*(set(r["tasks"]) for r in rules)) == TASKS, "task coverage")
    return data


def query(data, *, task, state=None, domain=None):
    check(task in TASKS and (state is None or state in STATES)
          and (domain is None or domain in DOMAINS), "query scope")
    rules = [r for r in data["rules"] if task in r["tasks"]
             and (state is None or r["state"] == state)
             and (domain is None or r["domain"] == domain)]
    refs = sorted({s for r in rules for s in r["sources"]})
    return dict(schema="gpu-av1.experience.query.v1", task=task,
                status="ADVISORY_ONLY" if rules else "NO_MATCH",
                formal_authority=False, default_promotion=False,
                dispatch_authority=False, base=data["base"],
                rules=rules, sources={s: data["sources"][s] for s in refs})


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--task", required=True, choices=sorted(TASKS))
    p.add_argument("--state", choices=sorted(STATES))
    p.add_argument("--domain", choices=sorted(DOMAINS))
    args = p.parse_args()
    print(json.dumps(query(load(), task=args.task, state=args.state, domain=args.domain),
                     indent=2, ensure_ascii=False, allow_nan=False))


if __name__ == "__main__":
    main()
