#!/usr/bin/env python3
"""Developer public test runner. Independent evaluator must qualify separately."""
import argparse, hashlib, json, os, pathlib, resource, subprocess, sys, tempfile

def pairs(items):
    out={}
    for k,v in items:
        if k in out: raise ValueError('duplicate output key')
        out[k]=v
    return out

def reject(v):raise ValueError('noninteger output')

def limits():
    resource.setrlimit(resource.RLIMIT_CPU,(10,10))
    resource.setrlimit(resource.RLIMIT_AS,(256*1024*1024,256*1024*1024))
    resource.setrlimit(resource.RLIMIT_FSIZE,(8*1024*1024,8*1024*1024))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))

def main():
    p=argparse.ArgumentParser()
    p.add_argument('input_dir',type=pathlib.Path)
    p.add_argument('results',type=pathlib.Path)
    args=p.parse_args()
    root=args.input_dir.resolve()
    m=json.loads((root/'manifest.json').read_bytes())
    if m['classification']!='PUBLIC_INPUTS_ONLY':raise ValueError('not public input package')
    candidate=pathlib.Path(__file__).resolve().parent/'candidate.py'
    result={}
    for r in m['records']:
        path=(root/r['path']).resolve()
        if not path.is_relative_to(root) or r['id'] in result:raise ValueError('manifest')
        raw=path.read_bytes()
        if len(raw)!=r['bytes'] or hashlib.sha256(raw).hexdigest()!=r['sha256']:raise ValueError('input digest')
        with tempfile.TemporaryDirectory(prefix='gpu-av1-public-case.') as cwd:
            out=pathlib.Path(cwd)/'stdout'
            err=pathlib.Path(cwd)/'stderr'
            with out.open('wb') as o,err.open('wb') as e:
                proc=subprocess.run(['unshare','-n','--',sys.executable,'-B',str(candidate),r['experiment']],input=raw,stdout=o,stderr=e,cwd=cwd,env={'PATH':'/usr/bin:/bin','LANG':'C.UTF-8','PYTHONHASHSEED':'0'},timeout=15,preexec_fn=limits)
            if proc.returncode or out.stat().st_size>=8*1024*1024 or err.stat().st_size>1024*1024:
                raise RuntimeError(f"candidate process failure: {r['id']}: exit {proc.returncode}; stderr {err.read_bytes()[:512]!r}")
            obj=json.loads(out.read_bytes().decode('utf-8'),object_pairs_hook=pairs,parse_float=reject,parse_constant=reject)
            if type(obj) is not dict:raise ValueError('result is not object')
            result[r['id']]=obj
    args.results.write_text(json.dumps(result,sort_keys=True,separators=(',',':'),allow_nan=False),encoding='utf-8')
    print('EXECUTED',len(result),'public candidate invocations')
if __name__=='__main__':main()
