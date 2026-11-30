"""Maximum legal plane and raw candidate count, with independent constant-plane costs."""
import base64,json,subprocess,sys,hashlib,struct
from pathlib import Path
def plane(value):
    w,h,p=1920,1080,2176
    raw=(bytes([value])*w+bytes([255-value])*(p-w))*h
    return dict(width=w,height=h,pitch=p,data=base64.b64encode(raw).decode()),hashlib.sha256(struct.pack('<III',w,h,p)+raw).hexdigest()
def main():
    pp=[plane(x) for x in (0,1,63,127,255)]
    # 128 distinct candidates per request, max coordinate extremes, clamped constant visible planes.
    keys=[[j,-64 if k%2 else 1143,-64+k] for j in range(4) for k in range(32)]
    q=dict(source=pp[0][0],references=[x[0] for x in pp[1:]],requests=[])
    for i in range(128):
        q['requests'].append(dict(x=1983,y=1143,width=64,height=64,metric='SAD' if i%2 else 'SSD',candidates=keys,K=16,attempt_limit=128))
    raw=json.dumps(q,separators=(',',':')).encode()
    p=subprocess.run([sys.executable,'-B',str(Path(__file__).with_name('run_resident.py'))],input=raw,capture_output=True,timeout=30)
    assert p.returncode==0,p.stderr[-2000:]
    r=json.loads(p.stdout);assert r['plane_ids']==[x[1] for x in pp]
    assert len(r['results'])==128
    vals=[1,63,127,255]
    for i,x in enumerate(r['results']):
        exp=[dict(key=k,cost=4096*(vals[k[0]] if i%2 else vals[k[0]]**2)) for k in sorted(keys)]
        assert x['admitted_vector']==x['universe_vector']==exp
        rank=sorted(exp,key=lambda a:(a['cost'],a['key']))[:16]
        assert x['ranking']==[dict(z,metric=q['requests'][i]['metric']) for z in rank]
        assert x['attempted']==x['evaluated']==128 and x['duplicates']==x['unprocessed']==0
        assert x['recall_ratio']==[16,16] and x['regret']==0
    d=[json.loads(l) for l in p.stderr.decode().splitlines() if l.startswith('{')][-1]
    assert d['plane_bytes']==11750400 and d['plane_uploads']==1 and d['launches']==2 and d['context_destroyed']
    assert d['scratch_peak_bound']<=128*1024*1024
    print(json.dumps(dict(raw_bytes=len(raw),planes=5,requests=128,raw_candidates=16384,exact_vectors=32768,device=d),sort_keys=True))
    print('C01_MAX_CAP_PASS')
if __name__=='__main__':main()
