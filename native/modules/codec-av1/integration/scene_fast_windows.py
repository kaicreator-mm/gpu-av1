"""Five pinned source windows, three bounded physical lane assignments."""
from contextlib import contextmanager
from pathlib import Path
from hashlib import sha256
import json
from schedule_portfolio import need,digest
from stream_output import digest_file
from expanded_source import SOURCE,SOURCE_SHA,FRAME,Slice
from expanded_scene import inspect
# Retain original fixed-GOP boundaries in addition to two scene cuts.
# The short windows replay only their available prefix frames.
TABLE=(
(0,120,'19be668272815a18f433fdd26b8d0a0c58bfa592ab1bba4411b9f2ff23d28970','fast-distinct-short-gop0','c6b009bbaacc5ebef34a3f7270616c2e80d0ccd687648e0e4e9bf8a48c731981','23cfc8dbd3c367e2451f9ea028e1e91fadc4147c404430cc3f9f6c2cce95b468','550d29d4e8044681921477aee375c838bf94e267daf3e6dfd253e287c24fd685',128),
(120,3,'0a1e23973b2dcc1f657bf9fdd2926d2aa28e97b4bb821636c1892e8fb8774fc9','fast-distinct-short-gop1','fee59fd83febfc72bcccd430ee4c16a02d0a39da518a4b25904ec4bbbc2bc896','e0b6230487d00b0ad9a79a7df0d75bc9f9822ac2c1055af174cba6266c3efaaf','63472dbcd569223bedfe9e956b5a632d88c2f0c6e93c6c411e1dcaacc6cedf4b',768),
(123,117,'e8781ec433b0265b8c89cad61eebd362ec60b95d6a1b60dc7df031cafc57992a','scene-restart','8140b19630eb6dc56b00346a1eddf1305991935948d019b2222ab92a791f6270','5efc3db586368620f7ae346b17f20cc6bdb31b21247269803e04b1dda6b7a764','77537480a008bf47376eebbdf03eaf7edb50ab9336f1c16977233da59f43f2ab',768),
(240,8,'e452310e51c2c993e04b96108393d773968f4c886b66bacefe6c15395cc1549d','fast-partition','e452310e51c2c993e04b96108393d773968f4c886b66bacefe6c15395cc1549d','87d817928f8833d208bae2bd537f95f71b33a1389ad990031a0024d21273cb9e','3714b1afcd967000cb58b7e5e19fb220052aa3000c3461ef08c2b09bdf04f1fb',768),
(248,112,'cd44d92172dacde84128d317f22e4b8cea6598a2f712c71a8e1a31ba71ef6ec6','scene-restart248','2deab949de70e360c614fb6a7de3b891596e96dc519543ac4e6553d3326b854c','3a686b525b40ab4357084632afe302c84241034b0fd125b7c413b129c8c291c0','2910fbc6e1ef00fb9624757656bd21de22513d8d1bad58562ba8ea92c9637e54',768),
)
LANES=((0,),(1,2),(3,4))
ROOT=Path('/home/cc/build/hw-r5-r5/d01-intra-depth-9c99283')

def window(i):
    need(type(i) is int and 0<=i<len(TABLE),'scene window ordinal')
    a,n,h,name,source,r,l,k=TABLE[i]
    return dict(ordinal=i,first=a,frames=n,source_sha256=SOURCE_SHA,segment_sha256=h,prefix_source_sha256=source,prefix_report_sha256=r,prefix_ledger_sha256=l,key_scale=k,cpu=next(j for j,v in enumerate(LANES) if i in v))

def prefix(i):
    s=window(i);d=ROOT/TABLE[i][3]/'encoded';r=d/'report.json';l=d/'frames.jsonl'
    need(digest_file(r)==s['prefix_report_sha256'] and digest_file(l)==s['prefix_ledger_sha256'],'scene prefix pins')
    p=json.loads(r.read_text());rows=[json.loads(a) for a in l.read_text().splitlines()]
    need(p['frames']==8 and p['keys']==[0] and p['dual_decoder_exact'] is True and p['product_qualified'] is False and p['ledger_sha256']==digest_file(l) and p['context']['source_sha256']==s['prefix_source_sha256'] and len(rows)==8,'scene prefix identity')
    return rows[:min(8,s['frames'])]

def inventory():
    x=inspect();need([c['index'] for c in x['cuts']]==[123,248],'scene cut inventory')
    windows=[window(i) for i in range(len(TABLE))]
    need([(r['first'],r['frames']) for r in windows]==[(r['first'],r['frames']) for r in x['plan']],'scene window plan')
    whole=sha256()
    with SOURCE.open('rb') as f:
        for s in windows:
            h=sha256()
            for _ in range(s['frames']):
                raw=f.read(FRAME);need(len(raw)==FRAME,'scene window source extent');h.update(raw);whole.update(raw)
            need(h.hexdigest()==s['segment_sha256'],'scene window source hash')
            prefix(s['ordinal'])
        need(not f.read(1) and whole.hexdigest()==SOURCE_SHA,'scene whole source hash')
    return dict(scene=x,windows=windows,lanes=[list(v) for v in LANES],formal_authority=False)

@contextmanager
def open_window(s):
    need(s==window(s['ordinal']) and SOURCE.resolve()==SOURCE and SOURCE.stat().st_size==360*FRAME,'scene window binding')
    with SOURCE.open('rb') as f:
        stream=Slice(f,s);yield stream
        need(stream.left==0,'scene window incomplete')

def binding(c):
    return digest(dict(manifest_id=digest(c),windows=[window(i) for i in range(len(TABLE))],lanes=LANES))
