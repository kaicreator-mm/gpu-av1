"""Six source-specific windows; one additional key at155, no formal authority."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import json
from schedule_portfolio import need,digest
from stream_output import digest_file
from expanded_source import SOURCE,SOURCE_SHA,FRAME,Slice
from scene_dc36_windows import ANCHOR,ANCHOR_PIN,ROOT,prefix as old_prefix,inventory as old_inventory
from scene_fast_windows import window as old_window

LANES=((0,4),(1,3),(2,5))
PREVIOUS=(0,1,2,None,3,4)
STAGE=ROOT.parent/'d01-scene-dc36-e385bf3'
PROPOSAL='181f548f4c1069a4d44c8284d3c25a81ab61d3e6596e5aaad530c2bcb9989ab8'
NEW_REPORT='1a25f38ae3293ec0db9e151a3fe76ebcd5ad0727a83fb07641ff2c56395b3798'
NEW_LEDGER='37f6fc6b61d50c582ecf5e0ba3d396c28d7dbfc531790ec26a7c97426e17919a'
NEW_PREFIX='9220faae1d61a47536b181831311d9492f3602ba736ed75d25bade7da42a13cb'
NEW_SOURCE='68e2bbaf30488e139fefbad10fcb0babb69f99e788b03600e500190770f9fc53'
FIRST_SOURCE='5509970079b64ed615c3c19805bc916d585c1794218c8556484bca87c8c6aaaf'

def window(i):
    need(type(i) is int and 0<=i<6,'split window ordinal')
    j=PREVIOUS[i]
    if j is None:
        s=dict(old_window(2),first=155,frames=85,segment_sha256=NEW_SOURCE,prefix_source_sha256=NEW_PREFIX,prefix_report_sha256=NEW_REPORT,prefix_ledger_sha256=NEW_LEDGER)
    else:
        s=old_window(j)
        if i==2:s=dict(s,frames=32,segment_sha256=FIRST_SOURCE)
    return dict(s,ordinal=i,cpu=next(k for k,v in enumerate(LANES) if i in v),split_scope='key155')

def prefix(i):
    s=window(i);j=PREVIOUS[i]
    if j is not None:return old_prefix(j)[:s['frames']]
    d=STAGE/'scene-split155/encoded';p=d/'report.json';l=d/'frames.jsonl'
    need(digest_file(p)==NEW_REPORT and digest_file(l)==NEW_LEDGER,'split new prefix pins')
    r=json.loads(p.read_text());rows=[json.loads(a) for a in l.read_text().splitlines()]
    need(r['frames']==8 and r['keys']==[0] and r['dual_decoder_exact'] is True and r['product_qualified'] is False and r['ledger_sha256']==NEW_LEDGER and r['context']['source_sha256']==NEW_PREFIX and len(rows)==8,'split new prefix identity')
    return rows

def inventory():
    base=old_inventory();q=STAGE/'scene-split-recalibrated.json'
    need(digest_file(q)==PROPOSAL,'split proposal pin')
    p=json.loads(q.read_text());need(p['physical_admission'] is False and p['selected']['split_frame']==155 and p['selected']['predicted']['lanes']==[list(v) for v in LANES],'split proposal identity')
    rows=[window(i) for i in range(6)];h=sha256()
    with SOURCE.open('rb') as f:
        for s in rows:
            q=sha256()
            for _ in range(s['frames']):
                b=f.read(FRAME);need(len(b)==FRAME,'split source extent');h.update(b);q.update(b)
            need(q.hexdigest()==s['segment_sha256'],'split source hash')
            prefix(s['ordinal'])
        need(not f.read(1) and h.hexdigest()==SOURCE_SHA,'split whole hash')
    return dict(base,windows=rows,lanes=[list(v) for v in LANES],dc_windows=[2,3],split_proposal=PROPOSAL)

@contextmanager
def open_window(s):
    need(s==window(s['ordinal']) and SOURCE.resolve()==SOURCE and SOURCE.stat().st_size==360*FRAME,'split window binding')
    with SOURCE.open('rb') as f:
        stream=Slice(f,s);yield stream
        need(stream.left==0,'split window incomplete')

def binding(c):
    return digest(dict(manifest_id=digest(c),windows=[window(i) for i in range(6)],lanes=LANES,proposal=PROPOSAL,anchor=ANCHOR_PIN,new_report=NEW_REPORT))
