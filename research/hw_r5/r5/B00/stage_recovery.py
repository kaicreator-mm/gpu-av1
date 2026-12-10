"""Stage an immutable-evidence-preserving B00 successor; never dispatch work."""
import argparse
import json
from pathlib import Path
import shutil
from formal_matrix_runner import exact_plan, verified_prefix, MATRIX, write
from benchmark_core import need, sha256


def inventory(root, rows):
    records = {}
    for row in rows:
        name = f'{row["ordinal"]:03d}-{row["run_id"]}'
        d = root/name
        need(d.is_dir() and not d.is_symlink(), 'run directory missing or symlink')
        files = {}
        for p in sorted(d.iterdir()):
            need(p.is_file() and not p.is_symlink(), 'unexpected run artifact')
            files[p.name] = sha256(p)
        need('receipt.json' in files and 'output.ivf' in files, 'missing raw receipt/IVF')
        records[name] = files
    return records


def stage(protocol, tuning, original, successor, *, prefix=24, failed_extent=28):
    original, successor = Path(original).resolve(), Path(successor).resolve()
    need(original.is_dir() and not successor.exists(), 'source/destination')
    need(original not in successor.parents and successor not in original.parents, 'overlapping roots')
    m = exact_plan(protocol, tuning)
    rows = m['runs']
    need(prefix == 24 and failed_extent == 28, 'only recorded interrupted group')
    names = [f'{r["ordinal"]:03d}-{r["run_id"]}' for r in rows[:failed_extent]]
    need(sorted(p.name for p in original.glob('[0-9][0-9][0-9]-*')) == sorted(names), 'unexpected source extent')
    before = inventory(original, rows[:failed_extent])
    for i,name in enumerate(names):
        files = before[name]
        need(('envelope.json' in files) == (i < 27), 'unexpected seal state')
    successor.mkdir(mode=0o700)
    for name in names[:prefix]:
        shutil.copytree(original/name, successor/name)
    need(inventory(successor, rows[:prefix]) == {k:before[k] for k in names[:prefix]}, 'copy drift')
    need(len(verified_prefix(successor,m)) == prefix, 'invalid complete prefix')
    need(inventory(original, rows[:failed_extent]) == before, 'original changed during stage')
    write(successor/'recovery-manifest.json',dict(
        status='STAGED_ONLY_NOT_EXECUTION_AUTHORITY', matrix_sha256=MATRIX,
        original=str(original), successor=str(successor), prefix=prefix,
        failed_group_ordinals=list(range(prefix,failed_extent)), original_inventory=before,
        original_preserved=True, formal_authority=False,
        action='rerun complete interrupted group only after prospective resource admission'))
    return successor/'recovery-manifest.json'


def main():
    p=argparse.ArgumentParser()
    for n in ('protocol','tuning','original','successor'):
        p.add_argument('--'+n,type=Path,required=True)
    a=p.parse_args()
    print(stage(json.loads(a.protocol.read_text()),json.loads(a.tuning.read_text()),a.original,a.successor))


if __name__=='__main__':
    main()
