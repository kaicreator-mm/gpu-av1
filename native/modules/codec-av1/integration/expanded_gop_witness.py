"""Bounded full GOP diagnostic with inherited exact prefix before publication."""
import json
from hashlib import sha256
from pathlib import Path
from schedule_portfolio import need
from stream_output import StreamOutput,digest_file

FULL_SOURCE='19be668272815a18f433fdd26b8d0a0c58bfa592ab1bba4411b9f2ff23d28970'
PREFIX_LEDGER='f5d15f9e0de51881f516afc05ce53b52eb53ced10e322a1ad97b9c4c8c941933'
PREFIX_SOURCE='c6b009bbaacc5ebef34a3f7270616c2e80d0ccd687648e0e4e9bf8a48c731981'

def load_prefix(path):
    p=Path(path);need(digest_file(p)==PREFIX_LEDGER,'expanded prefix ledger pin')
    rows=tuple(json.loads(x) for x in p.read_text().splitlines())
    need(len(rows)==8 and all(r['index']==i and r['key']==(i==0) and r['evidence']['qindex']==8 for i,r in enumerate(rows)),'expanded prefix ledger extent')
    return rows

def check_prefix(rows,index,packet,recon,key):
    if index>=len(rows):return
    r=rows[index]
    need(r['index']==index and r['key'] is key and r['packet_sha256']==sha256(packet).hexdigest() and r['recon_sha256']==sha256(recon).hexdigest(),'expanded full GOP prefix drift')

class WitnessOutput(StreamOutput):
    def __init__(self,*args,prefix,distinct=False,**kwargs):
        need(type(distinct) is bool and kwargs.get('frames') in (8,120) and (len(prefix)==8 or distinct and kwargs.get('frames')==120 and len(prefix)==0),'expanded full GOP witness scope')
        self.prefix=prefix;self.checked=0
        super().__init__(*args,**kwargs)
    def append_committed(self,index,packet,recon,key,*,evidence=None):
        try:
            check_prefix(self.prefix,index,packet,recon,key)
            need(key==(index==0),'expanded closed GOP key scope')
            super().append_committed(index,packet,recon,key,evidence=evidence)
            self.checked+=int(index<len(self.prefix))
            self.ledger.flush()
        except BaseException:self.abort();raise
    def seal(self,*args,**kwargs):
        need(self.checked==len(self.prefix),'expanded prefix witness missing')
        self.context['exact_prefix_frames']=self.checked
        self.context['prefix_ledger_sha256']=PREFIX_LEDGER if self.prefix else None
        return super().seal(*args,**kwargs)
