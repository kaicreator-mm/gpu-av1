"""Same scene plan, native DC36 only on measured critical window."""
import json
from schedule_portfolio import need,digest
from stream_output import digest_file
from scene_fast_windows import window,open_window,LANES,inventory as original_inventory,ROOT

ANCHOR=ROOT.parent/'d01-native-dc36-68da529/anchor-dc36.so'
ANCHOR_PIN='4ba2a80c374c2ad54c9beaef4b8a2c9f846d2028b91296d94426e596c78857df'
BASE_REPORT='0ace6a4bd0dd4e8a7f44f4901cffff71977ae258b43261a1e30ec7a6ff468f87'
DC_REPORT='d0654437323e6205b900f8c467542f7be39a0b2a3d7925ee2c35e6faaa715361'
DC_LEDGER='c4c612ee0ab1fc237437763d8de868f8b95cff0b66a05db309a7e18ef9772c33'

def prefix(i):
    s=window(i);base=ROOT/'scene-fast360/encoded';p=base/'report.json'
    need(digest_file(p)==BASE_REPORT,'DC36 parent report pin')
    r=json.loads(p.read_text());x=r['context']
    need(r['frames']==360 and r['dual_decoder_exact'] is True and r['product_qualified'] is False and len(x['execution'])==5,'DC36 parent identity')
    e=x['execution'][i];need(e['window']==s,'DC36 original window')
    d,pin=(ROOT/'scene-fast-dc-full/encoded',DC_REPORT) if i==2 else (base/f'window-{i:05d}/encoded',e['report_sha256'])
    r=d/'report.json';l=d/'frames.jsonl'
    need(digest_file(r)==pin,'DC36 exact report')
    p=json.loads(r.read_text());x=p['context'];rows=[json.loads(a) for a in l.read_text().splitlines()]
    need(p['frames']==s['frames'] and p['keys']==[0] and p['dual_decoder_exact'] is True and p['product_qualified'] is False and p['ledger_sha256']==digest_file(l) and x['source_sha256']==s['segment_sha256'] and x['scene_window']==s and len(rows)==s['frames'],'DC36 full reference')
    if i==2:need(p['ledger_sha256']==DC_LEDGER and len(x['dc_search'])==116,'DC36 reference policy')
    need(all(a['index']==j and a['key']==(j==0) for j,a in enumerate(rows)),'DC36 reference order')
    return rows

def binding(c):
    return digest(dict(manifest_id=digest(c),base_report=BASE_REPORT,dc_report=DC_REPORT,dc_ledger=DC_LEDGER,anchor=ANCHOR_PIN,dc_windows=[2],lanes=LANES))

def inventory():
    inv=original_inventory()
    need(digest_file(ANCHOR)==ANCHOR_PIN,'DC36 native anchor pin')
    for i in range(5):prefix(i)
    return dict(inv,dc_windows=[2],anchor_dc36_sha256=ANCHOR_PIN,base_report=BASE_REPORT,dc_report=DC_REPORT)
