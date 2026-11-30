#!/usr/bin/env python3
"""Public Oracle input packaging only; no candidate execution or expected values in output."""
import argparse
import hashlib
import json
from pathlib import Path

HEAD = 'c330491719b847627e2305cebf0937f160e46565'
SEMANTIC_SHA = '4954791b00ca1fdd9483ef03fc251014e35c5bcfb17d6ae5bccb9a12b2723123'
RAW_SHA = 'a1ae56be79866492a2abf60596150d96812036403c70f65791de88ee74c66057'
EXPERIMENTS = {'X01-A', 'X03-A', 'X07-A'}

def digest(b):
    return hashlib.sha256(b).hexdigest()

def exact_json(x):
    return json.dumps(x, sort_keys=True, separators=(',', ':'), ensure_ascii=False, allow_nan=False).encode('utf-8')

def prepare(root, out):
    semantic = (root / 'public-oracle.json').read_bytes()
    raw = (root / 'raw-manifest.json').read_bytes()
    if digest(semantic) != SEMANTIC_SHA or digest(raw) != RAW_SHA:
        raise ValueError('Oracle digest mismatch')
    p, m = json.loads(semantic), json.loads(raw)
    if p['head'] != HEAD or m['head'] != HEAD or p['contracts'] != m['contracts']:
        raise ValueError('Oracle identity mismatch')
    rows = []
    for c in p['cases']:
        rows.append((c['id'], c['experiment'], exact_json(c['input'])))
    for c in m['records']:
        src = (root / c['path']).resolve()
        if not src.is_relative_to(root.resolve()):
            raise ValueError('raw path escapes qualification root')
        b = src.read_bytes()
        if len(b) != c['bytes'] or digest(b) != c['sha256']:
            raise ValueError('raw input mismatch')
        rows.append((c['id'], c['experiment'], b))
    if len(rows) != 70 or len({x[0] for x in rows}) != 70:
        raise ValueError('case count/identity mismatch')
    if any(e not in EXPERIMENTS for _, e, _ in rows):
        raise ValueError('unknown experiment')
    out.mkdir(parents=True, exist_ok=False)
    records = []
    for n, (case, exp, b) in enumerate(rows):
        name = f'{n:03d}.input'
        (out / name).write_bytes(b)
        records.append({'id': case, 'experiment': exp, 'path': name, 'bytes': len(b), 'sha256': digest(b)})
    manifest = {'head': HEAD, 'contracts': p['contracts'], 'classification': 'PUBLIC_INPUTS_ONLY', 'records': records}
    (out / 'manifest.json').write_bytes(exact_json(manifest))
    print(f'PACKAGED {len(records)} public inputs; no expected outputs copied')

if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('qualification_dir', type=Path)
    parser.add_argument('output_dir', type=Path)
    args = parser.parse_args()
    prepare(args.qualification_dir, args.output_dir)
