"""Owner adapter unit tests with minimal inherited-contract doubles.
Actual inherited C02 owner replay is performed separately on V100.
"""
import hashlib
import unittest
from types import SimpleNamespace
from dataclasses import dataclass
from wide_reference import FRAME,INTERNAL,sample_luma,owner_type
from wide_rolling import encode_group
from wide_gop import FRAME as VFRAME,packets

@dataclass(frozen=True)
class Plan:
    index:int;generation:int;key:bool;selected_slot:object;selected_index:object;refresh_slot:object;reference:object;reason:str;scores:tuple
class Base:
    def __init__(self,g):
        assert g==INTERNAL;self.frame_bytes=FRAME;self.generation=0;self.next_index=0;self.slots=[None]*8
class Rolling(Base):
    def get(self,index,generation):
        assert self.active.index==index and self.active.generation==generation;return self.active.reference
    def publish_selected(self,p,r):
        assert self.active is p and len(r)==FRAME
        if p.key:
            self.generation+=1;self.slots=[(p.index,self.generation,r)]*8;self.last_key=p.index
        else:self.slots[p.refresh_slot]=(p.index,self.generation,r)
        self.next_index+=1;self.active=None;return [s[0] for s in self.slots]
    def abort(self):self.failed=True;self.active=None

def pad(raw,g):
    out=[];off=0
    for s in (1,2,2):
        w,h=1920//s,1080//s;p=raw[off:off+w*h];off+=w*h;out.append(p+p[-w:]*(8//s))
    return b''.join(out)
def visible(raw):
    out=[];off=0
    for s in (1,2,2):
        w,h=1920//s,1088//s;out.append(raw[off:off+w*(1080//s)]);off+=w*h
    return b''.join(out)

class WideReferenceTests(unittest.TestCase):
    def owner(self):return owner_type(Rolling,Base,Plan)(4)
    def test_sampling_visible_extent(self):
        raw=bytearray(FRAME);raw[1072*1920:1073*1920]=bytes([17])*1920;raw[1080*1920:]=bytes([255])*(FRAME-1080*1920)
        self.assertEqual(len(sample_luma(bytes(raw))),8160);self.assertEqual(sum(sample_luma(bytes(raw))),17*120)
    def test_old_reference_selected_and_refresh(self):
        o=self.owner();a,b=bytes(FRAME),bytes([9])*FRAME
        p=o.begin(0,a,None,b);self.assertTrue(p.key);o.publish_selected(p,a)
        p=o.begin(1,b,a,a);o.publish_selected(p,b)
        p=o.begin(2,a,b,b);self.assertFalse(p.key);self.assertEqual((p.selected_slot,p.selected_index,p.refresh_slot),(1,0,1));self.assertIs(o.get(2,p.generation),a)
        o.publish_selected(p,a);p=o.begin(3,b,a,None);self.assertEqual(p.selected_index,1)
    def test_cut_and_fault(self):
        o=self.owner();a,b=bytes(FRAME),bytes([255])*FRAME
        o.publish_selected(o.begin(0,a,None,b),a);p=o.begin(1,b,a,b);self.assertTrue(p.key);self.assertEqual(p.reason,'lookahead-cut')
        with self.assertRaisesRegex(ValueError,'ordered picture'):o.begin(1,b,a,b)
        self.assertTrue(o.failed)
    def test_group_adapter_selected_reference_and_visible_ledger(self):
        a,b=bytes(VFRAME),bytes([9])*VFRAME;raw=a+b+a+b;o=self.owner();refs=[]
        def frame(src,i,native,g,**kw):
            self.assertEqual(kw['visible_height'],1080);refs.append(kw.get('reference'));return b't',src,dict(tile=dict(symbols=[]))
        def timing(g,pk,rel,keys):return dict(frames=[dict(index=i,presentation=str(i+1),removal=str(i),slots=[0]*8) for i in range(len(pk))],peak_pool=1)
        prior=SimpleNamespace(seq=lambda *x:(b's',None),header=lambda *x:(b'h',None),obu=lambda *x:b'o')
        ivf,recon,l,m=encode_group(raw,4,SimpleNamespace(geometry=INTERNAL,qindex=208,max_frames=4),owner=o,edge_pad=pad,visible_pixels=visible,prior=prior,selected_header=lambda *x:(b'i',None),encode_frame=frame,timing=timing)
        self.assertEqual(len(packets(ivf,4)),4);self.assertEqual(recon,raw);self.assertEqual(refs[2],pad(a,None));self.assertEqual(l['frames'][2]['rolling']['selected_index'],0);self.assertEqual(l['frames'][2]['recon_sha256'],hashlib.sha256(pad(a,None)).hexdigest());self.assertEqual(l['level']['frames'][2]['slots'],l['frames'][2]['slots']);self.assertIsNone(m['device'])
if __name__=='__main__':unittest.main()
