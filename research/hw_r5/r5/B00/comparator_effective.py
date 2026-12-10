"""Read-only requested/effective comparator audit; never qualifies timing.
Historical logs not hash-bound by their original receipt remain observational.
"""
import argparse
import hashlib
import json
from pathlib import Path
import re
from fractions import Fraction


def need(ok, message):
    if not ok:
        raise ValueError(message)


def sha(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def option(cmd, key):
    indexes = [i for i, v in enumerate(cmd) if v == key]
    need(len(indexes) == 1 and indexes[0] + 1 < len(cmd), 'missing/ambiguous ' + key)
    return cmd[indexes[0]+1]


def one(pattern, log, label):
    values = re.findall(pattern, log, re.MULTILINE)
    need(len(values) == 1, 'missing/ambiguous ' + label)
    return values[0]


def inspect(receipt, log):
    arm = receipt['arm']; cmd = receipt['command']
    need(arm in ('svt-p10', 'svt-p12', 'aom-good8', 'aom-rt8'), 'unknown arm')
    need(option(cmd, '-crf') == str(receipt['crf']) and option(cmd, '-g') == str(receipt['gop']), 'command/receipt drift')
    result = dict(arm=arm, requested_crf=receipt['crf'], requested_gop=receipt['gop'], formal_authority=False)
    if arm.startswith('aom'):
        need(option(cmd, '-c:v') == 'libaom-av1' and option(cmd, '-cpu-used') == '8', 'AOM command drift')
        usage = 'good' if arm == 'aom-good8' else 'realtime'
        need(option(cmd, '-usage') == usage and all(option(cmd,k)==v for k,v in (('-row-mt','1'),('-lag-in-frames','0'),('-auto-alt-ref','0'))), 'AOM command drift')
        return dict(result, status='REQUEST_ONLY_EFFECTIVE_UNOBSERVED', requested_cpu_used=8, requested_usage=usage)
    requested = int(arm[5:])
    need(option(cmd, '-c:v') == 'libsvtav1' and option(cmd, '-preset') == str(requested), 'SVT command drift')
    version = one(r'^Svt\[info\]: SVT \[version\]:\s*SVT-AV1 Encoder Lib (\S+)\s*$', log, 'SVT version')
    effective = int(one(r'^Svt\[info\]: SVT \[config\]: preset / tune / pred struct[^\n]*:\s*(\d+)\s*/[^\n]*$', log, 'effective preset'))
    crf = int(one(r'^Svt\[info\]: SVT \[config\]: BRC mode / rate factor[^\n]*:\s*CRF\s*/\s*(\d+)\s*$', log, 'effective CRF'))
    w,h,fn,fd = map(int,one(r'^Svt\[info\]: SVT \[config\]: width / height / fps numerator / fps denominator[^\n]*:\s*(\d+)\s*/\s*(\d+)\s*/\s*(\d+)\s*/\s*(\d+)\s*$',log,'effective geometry'))
    gop = int(one(r'^Svt\[info\]: SVT \[config\]: gop size / mini-gop size / key-frame type[^\n]*:\s*(\d+)\s*/[^\n]*$',log,'effective GOP'))
    need((w,h,Fraction(fn,fd),gop,crf)==(receipt['width'],receipt['height'],receipt['fps'],receipt['gop'],receipt['crf']), 'effective geometry/GOP/CRF drift')
    mappings = [(int(a),int(b)) for a,b in re.findall(r'^Svt\[warn\]: Preset M(\d+) is mapped to M(\d+)\.\s*$',log,re.MULTILINE)]
    need(mappings == ([] if requested==effective else [(requested,effective)]), 'unexplained or conflicting preset mapping')
    return dict(result, status='OBSERVED_EXACT' if requested==effective else 'OBSERVED_MAPPED', requested_preset=requested,
                effective_preset=effective, effective_crf=crf, effective_gop=gop, svt_version=version)


def audit_run(root):
    root = Path(root)
    rp, lp, ivf = (root/n for n in ('receipt.json','encode.log','output.ivf'))
    ids = {p.name:sha(p) for p in (rp,lp,ivf)}
    r = json.loads(rp.read_text())
    need(r['ivf_sha256']==ids['output.ivf'], 'IVF digest drift')
    if 'encode_log_sha256' in r:
        need(r['encode_log_sha256']==ids['encode.log'], 'log digest drift')
    result = inspect(r,lp.read_text())
    need(ids=={p.name:sha(p) for p in (rp,lp,ivf)}, 'artifact changed during audit')
    return dict(result, artifact_sha256=ids, log_binding='ORIGINAL_RECEIPT' if 'encode_log_sha256' in r else 'READBACK_ONLY')


if __name__ == '__main__':
    p=argparse.ArgumentParser();p.add_argument('run_dirs',nargs='+',type=Path);a=p.parse_args()
    print(json.dumps([audit_run(d) for d in a.run_dirs],indent=2,allow_nan=False))
