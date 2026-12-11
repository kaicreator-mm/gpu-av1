import hashlib
import os
import unittest
from pathlib import Path
from types import SimpleNamespace
from wide_filters import (VisibleFilters,FRAME,LEVELS,CDEF,maps,sha,verify_filter_frames)
from wide_rolling import encode_group
from test_wide_reference import pad,visible,WideReferenceTests,INTERNAL
from stream_output import digest_file

def ledger():
    return dict(blocks=[dict(x=i%30,y=i//30,split=i==0) for i in range(510)],skip_grid=[True]*2040,tile=dict(symbols=[]))

class Tests(unittest.TestCase):
    def test_maps_and_partial(self):
        l=ledger();a,b=maps(l);self.assertEqual((len(a),len(b),a[0]),(510,2040,1))
        l['blocks'][-1]['split']=True
        with self.assertRaisesRegex(ValueError,'partial split'):maps(l)

    def test_filter_publication_and_failure(self):
        a=bytes(FRAME);b=bytes([1])*FRAME;o=WideReferenceTests().owner();refs=[]
        class Filter:
            levels=LEVELS;cdef=CDEF
            def apply(self,shown,l):
                flags,skip=maps(l)
                return b,dict(provider='native-cpu-visible',levels=LEVELS,cdef=CDEF,omitted=['restoration'],
                    stages=[dict(stage='deblock',input_sha256=sha(shown),output_sha256=sha(b)),dict(stage='cdef',input_sha256=sha(b),output_sha256=sha(b))],
                    split_map_sha256=sha(flags),skip_map_sha256=sha(skip))
        def frame(src,i,nat,g,**kw):
            refs.append(kw.get('reference'));return b't',src,ledger()
        def timing(g,pk,rel,keys):return dict(frames=[dict(index=i,presentation=str(i+1),removal=str(i),slots=[0]*8) for i in range(len(pk))],peak_pool=1)
        calls=[]
        prior=SimpleNamespace(seq=lambda *x:(calls.append(x) or b's',None),header=lambda *x:(calls.append(x) or b'h',None),obu=lambda *x:b'o')
        def header(*x):calls.append(x);return b'i',None
        kwargs=dict(owner=o,edge_pad=pad,visible_pixels=visible,prior=prior,selected_header=header,encode_frame=frame,timing=timing,filters=Filter())
        _,r,l,m=encode_group(a*4,4,SimpleNamespace(geometry=INTERNAL,qindex=208,max_frames=4),**kwargs)
        self.assertEqual(r,b*4);self.assertEqual(refs[1],pad(b,None));self.assertEqual(calls[0],((1920,1080),True,False));self.assertEqual(calls[1],(208,LEVELS,CDEF,None,False))
        self.assertEqual(verify_filter_frames(l['frames'])['stages'],8)
        l['frames'][1]['rolling']['reference_sha256']='0'*64
        with self.assertRaisesRegex(ValueError,'lineage'):verify_filter_frames(l['frames'])
        o=WideReferenceTests().owner();kwargs['owner']=o
        def fail(*x):raise RuntimeError('filter fault')
        kwargs['filters'].apply=fail
        with self.assertRaisesRegex(RuntimeError,'filter fault'):encode_group(a*4,4,SimpleNamespace(geometry=INTERNAL,qindex=208,max_frames=4),**kwargs)
        self.assertTrue(o.failed);self.assertEqual(o.next_index,0)

    @unittest.skipUnless(os.environ.get('WIDE_FILTER_LIB'),'actual native library required')
    def test_native_visible_filters(self):
        # Nontrivial synthetic visible pixels, mixed top partition and one
        # active bottom CDEF cell. Independent scalar oracle uses visible
        # geometry and the same admitted bottom NONE constraint.
        import deblock,cdef
        from unittest.mock import patch
        p=Path(os.environ['WIDE_FILTER_LIB']).resolve();f=VisibleFilters(dict(path=str(p),sha256=digest_file(p)))
        l=ledger();l['skip_grid'][-1]=False
        raw=bytes(96+(x//32+y//32)%4*3+(x+y)%2 for y in range(1080) for x in range(1920))+bytes([128])*(FRAME-1920*1080)
        flags,skip=maps(l)
        def edge_map(g,splits=None):
            self.assertEqual(g,(1920,1080))
            return [(i//120*30+(i%60)//2,((i//60)%2)*2+i%2 if splits[i//120*30+(i%60)//2] else -1) for i in range(2040)]
        with patch.object(deblock,'edge_map',edge_map):d=deblock.apply(raw,(1920,1080),list(map(bool,flags)),LEVELS[0],LEVELS[2],LEVELS[4])
        with patch.object(cdef,'validate',lambda *args:CDEF):expected=cdef.apply(d,(1920,1080),list(map(bool,skip)),CDEF)
        got,proof=f.apply(raw,l)
        self.assertEqual(got,expected);self.assertEqual(proof['stages'][0]['output_sha256'],sha(d));self.assertNotEqual(raw,got)
        print('WIDE_FILTER_ACTUAL',sha(raw),sha(d),sha(got),flush=True)
if __name__=='__main__':unittest.main()
