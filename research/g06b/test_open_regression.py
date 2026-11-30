"""Open regression: public controls and previously revealed CPU acceptance fixtures.
Not independent or fresh hidden tests. Only X01/X03 applicable to semantic adapters.
"""
import json,sys,tarfile,zipfile,hashlib,collections
from pathlib import Path
from driver import Device,compile_kernel
from semantic import evaluate,x01_invalid,x03_invalid,Invalid
from candidate import parse

def hashb(x):return hashlib.sha256(x).hexdigest()
def canon(x):return json.dumps(x,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def eq(a,b,projection=False):
    if type(a)!=type(b):return False
    if isinstance(b,dict):return (projection or a.keys()==b.keys()) and all(k in a and eq(a[k],v,projection) for k,v in b.items())
    if isinstance(b,list):return len(a)==len(b) and all(eq(x,y,projection) for x,y in zip(a,b))
    return a==b

class Lazy:
    def __init__(self):self.device=None;self.cubin=None
    def __call__(self):
        if self.device is None:
            self.cubin=compile_kernel(Path(__file__).with_name('kernels.cu').read_bytes())
            self.device=Device(self.cubin)
        return self.device
    def launches(self):return self.device.launches if self.device else 0
    def close(self):
        if self.device:
            errors=self.device.close()
            if errors:raise RuntimeError(errors)

def cases(pub,reg):
    with zipfile.ZipFile(pub) as z:
        assert z.testzip() is None
        for c in json.loads(z.read('public-oracle.json'))['cases']:yield 'public',c,canon(c['input']),False
        for c in json.loads(z.read('raw-manifest.json'))['records']:
            raw=z.read(c['path']);assert hashb(raw)==c['sha256'] and len(raw)==c['bytes']
            yield 'public',c,raw,c['compare']=='projection'
    with tarfile.open(reg) as t:
        for c in json.load(t.extractfile('fresh-hidden.json'))['cases']:
            raw=bytes.fromhex(c['raw_hex']) if 'raw_hex' in c else canon(c['input'])
            if 'pad_to' in c:
                assert len(raw)<=c['pad_to'];raw+=b' '*(c['pad_to']-len(raw))
            yield 'open',c,raw,c['projection']

def main():
    pub,reg=map(Path,sys.argv[1:])
    assert hashb(pub.read_bytes())=='90cc590038605f4bb8005c12a5d384a142dc984969afe2624badedd831134f7f'
    assert hashb(reg.read_bytes())=='c8380c1c42bc68181afe4eacb33ded38f811a5496f65e7c7594526d60d1bcf33'
    dev=Lazy();counts=collections.Counter();fail=[]
    try:
        for group,c,raw,projection in cases(pub,reg):
            exp=c['experiment']
            if exp=='X07-A':
                counts[group,exp,'not_applicable_physical_adapter']+=1;continue
            for variant in (['metric_serial','metric_cta'] if exp=='X01-A' else ['trial']):
                start=dev.launches()
                try:q=parse(raw,2*1024*1024,16)
                except (Invalid,UnicodeError,json.JSONDecodeError,RecursionError,ValueError):
                    actual=x01_invalid() if exp=='X01-A' else x03_invalid()
                else:actual=evaluate(exp,q,dev,variant)
                launches=dev.launches()-start
                if actual['outcome']=='INVALID_REQUEST' and launches:raise RuntimeError('invalid request launched GPU')
                ok=eq(actual,c['expected'],projection)
                row=dict(group=group,id=c['id'],experiment=exp,variant=variant,passed=ok,launches=launches,input_sha256=hashb(raw),output_sha256=hashb(canon(actual)))
                if not ok:
                    row['expected']=c['expected'];row['actual']=actual;fail.append(row)
                print(json.dumps(row,sort_keys=True),flush=True)
                counts[group,exp,variant,'pass' if ok else 'fail']+=1
        print(json.dumps(dict(summary=[list(k)+[v] for k,v in sorted(counts.items())],failures=len(fail),launches=dev.launches(),peak_device_bytes=dev.device.peak if dev.device else 0)),flush=True)
    finally:dev.close()
    if fail:raise SystemExit(1)
    print('OPEN_REGRESSION_PASS')
if __name__=='__main__':main()
