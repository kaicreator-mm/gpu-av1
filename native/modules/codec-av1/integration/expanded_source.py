"""Pinned distinct BBB360 source inventory; bounded read-only GOP windows."""
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
from schedule_portfolio import need,digest
from wide_gop import FRAME

SOURCE=Path('/home/cc/build/hw-r5-r5/b00-tuning.23BPBH/bbb-full/tuning.yuv')
SOURCE_SHA='d2d274b352bdf4284d79f20dd478c58f880c21a42eb05d4b1479701e0c2192fa'
HASHES=(
    '19be668272815a18f433fdd26b8d0a0c58bfa592ab1bba4411b9f2ff23d28970',
    '1cb8b7072647c234b67e92b085a033f74e978038a7aa7e794bc86022fe5ed51b',
    'ffbb9e86c985369b8df40a919769b6fd227243a246cfe3909aef289a7f0d1189',
)
PREFIXES=(
    'c6b009bbaacc5ebef34a3f7270616c2e80d0ccd687648e0e4e9bf8a48c731981',
    'fee59fd83febfc72bcccd430ee4c16a02d0a39da518a4b25904ec4bbbc2bc896',
    'e452310e51c2c993e04b96108393d773968f4c886b66bacefe6c15395cc1549d',
)

def segment(i):
    need(type(i) is int and 0<=i<3,'expanded distinct GOP ordinal')
    return dict(gop=i,first=120*i,frames=120,source=str(SOURCE),source_sha256=SOURCE_SHA,segment_sha256=HASHES[i],prefix_sha256=PREFIXES[i])

def verify_segment(s):
    need(type(s) is dict and type(s.get('gop')) is int and s==segment(s['gop']),'expanded distinct segment identity')
    need(SOURCE.resolve()==SOURCE and SOURCE.is_file() and SOURCE.stat().st_size==360*FRAME,'expanded distinct source extent')
    return s

def verify_source():
    whole=sha256()
    with SOURCE.open('rb') as f:
        need(SOURCE.resolve()==SOURCE and SOURCE.stat().st_size==360*FRAME,'expanded distinct full extent')
        for i in range(3):
            h=sha256();p=sha256()
            for j in range(120):
                raw=f.read(FRAME);need(len(raw)==FRAME,'expanded distinct truncated source')
                whole.update(raw);h.update(raw)
                if j<8:p.update(raw)
            need(h.hexdigest()==HASHES[i] and p.hexdigest()==PREFIXES[i],'expanded distinct segment drift')
        need(not f.read(1) and whole.hexdigest()==SOURCE_SHA,'expanded distinct source drift')
    return dict(source=str(SOURCE),source_sha256=SOURCE_SHA,frames=360,segments=[segment(i) for i in range(3)],formal_authority=False)

class Slice:
    def __init__(self,f,s):
        self.f=f;self.left=s['frames']*FRAME;f.seek(s['first']*FRAME)
    def read(self,n):
        need(type(n) is int and 0<=n<=FRAME,'expanded bounded source read')
        if not self.left:return b''
        want=min(n,self.left);raw=self.f.read(want)
        need(len(raw)==want,'expanded source slice truncated')
        self.left-=want;return raw

@contextmanager
def open_slice(s):
    verify_segment(s)
    with SOURCE.open('rb') as f:
        stream=Slice(f,s);yield stream
        need(stream.left==0,'expanded source slice incomplete')

def binding(c,plan):
    return digest(dict(manifest_id=digest(c),plan=plan,source_sha256=SOURCE_SHA,segments=[segment(i) for i in range(3)]))
