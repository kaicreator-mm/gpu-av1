"""Read-only comparison of completed, same-source expanded diagnostic streams."""
import argparse
import json
import struct
from hashlib import sha256
from pathlib import Path
from schedule_portfolio import need
from stream_output import digest_file
from expanded_executor import verify_compute, FULL_SOURCE, PREFIX_SOURCE

def read_completed(directory, report_pin, *, expected_source=None):
    d=Path(directory);rp=d/'report.json';lp=d/'frames.jsonl';ivf=d/'selected.ivf'
    need(digest_file(rp)==report_pin,'expanded comparison report pin')
    r=json.loads(rp.read_text());x=r['context'];n=r['frames']
    need(type(n) is int and n in (8,120) and r['keys']==[0] and r['dual_decoder_exact'] is True and r['product_qualified'] is False,'expanded comparison terminal scope')
    source=FULL_SOURCE if n==120 else PREFIX_SOURCE
    if expected_source is not None:
        from expanded_source import HASHES
        need(n==120 and expected_source in HASHES,'expanded distinct comparison source scope')
        source=expected_source
    verify_compute(x,n,source)
    need(digest_file(lp)==r['ledger_sha256'] and digest_file(ivf)==r['ivf_sha256'],'expanded comparison asset drift')
    rows=tuple(json.loads(l) for l in lp.read_text().splitlines())
    need(len(rows)==n,'expanded comparison ledger extent')
    total=0
    with ivf.open('rb') as f:
        h=f.read(32);need(len(h)==32,'expanded comparison IVF header')
        sig,version,hlen,fourcc,w,hgt,rate,scale,count,res=struct.unpack('<4sHH4sHHIIII',h)
        need((sig,version,hlen,fourcc,w,hgt,rate,scale,count,res)==(b'DKIF',0,32,b'AV01',1920,1080,30,1,n,0),'expanded comparison IVF geometry')
        for i,row in enumerate(rows):
            h=f.read(12);need(len(h)==12,'expanded comparison packet header')
            size,pts=struct.unpack('<IQ',h)
            need(0<size<=50000 and pts==i and row['index']==i and row['key']==(i==0) and row['bits']==8*size and row['evidence']['qindex']==8,'expanded comparison packet scope')
            payload=f.read(size);need(len(payload)==size and sha256(payload).hexdigest()==row['packet_sha256'],'expanded comparison packet hash')
            need(type(row['recon_sha256']) is str and len(row['recon_sha256'])==64 and all(c in '0123456789abcdef' for c in row['recon_sha256']),'expanded comparison reconstruction hash')
            total+=size
        need(not f.read(1),'expanded comparison trailing bytes')
    return r,rows,total

def compare(old,new,old_pin,new_pin):
    a,ar,ab=read_completed(old,old_pin);b,br,bb=read_completed(new,new_pin)
    n=a['frames']
    need(n==b['frames'] and a['context']['source_sha256']==b['context']['source_sha256'],'expanded comparison workload')
    need(all((x['packet_sha256'],x['recon_sha256'],x['bits'])==(y['packet_sha256'],y['recon_sha256'],y['bits']) for x,y in zip(ar,br)) and ab==bb and a['ivf_sha256']==b['ivf_sha256'] and a['recon_sha256']==b['recon_sha256'],'expanded comparison drift')
    t0=a['context']['wall_ns'];t1=b['context']['wall_ns']
    return dict(status='EXACT_SCOPED_COMPARISON',frames=n,packet_recon_exact=n,payload_bytes=ab,source_sha256=a['context']['source_sha256'],ivf_sha256=a['ivf_sha256'],recon_sha256=a['recon_sha256'],baseline_report_sha256=old_pin,candidate_report_sha256=new_pin,baseline_wall_ns=t0,candidate_wall_ns=t1,wall_ratio=t0/t1,formal_authority=False)

def main():
    p=argparse.ArgumentParser()
    for k in ('baseline','candidate'):p.add_argument('--'+k,type=Path,required=True)
    for k in ('baseline-pin','candidate-pin'):p.add_argument('--'+k,required=True)
    a=p.parse_args()
    print(json.dumps(compare(a.baseline,a.candidate,a.baseline_pin,a.candidate_pin),sort_keys=True))
if __name__=='__main__':main()
