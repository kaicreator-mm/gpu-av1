import struct,unittest
import encode_cli
from partition_motion_gpu import compact_spans,locations
from wide_rolling import verify_motion
from test_gpu_av1_file_cli import FileTests
from gpu_av1_cli import read_config
class CompactTests(unittest.TestCase):
    def test_packed_spans_arbitrary_physical_order(self):
        blocks=[(0,0,64),(0,0,32),(1,0,32),(0,32,64)]
        v=[(16,0,4,0,5,2,1536),(16,0,0,4,5,2,0),(16,0,16,0,5,5,-1),(0,0,0,0,-1,-1,-1)]
        pack=lambda: b''.join(struct.pack('<7i',*x) for x in v)
        self.assertEqual(compact_spans(blocks,pack(),7680,7680),[(1536,7680),(0,1536)])
        v[1]=(*v[1][:6],1536)
        with self.assertRaisesRegex(RuntimeError,'gap/overlap'):compact_spans(blocks,pack(),7680,7680)
        v[1]=(*v[1][:6],0)
        with self.assertRaisesRegex(RuntimeError,'coverage'):compact_spans(blocks,pack(),9216,9216)
        v[2]=(*v[2][:6],0)
        with self.assertRaisesRegex(RuntimeError,'integer prediction'):compact_spans(blocks,pack(),7680,7680)
    def test_capacity_and_zero(self):
        blocks=tuple(locations((1920,1088)))
        self.assertEqual(sum(n*n*3//2 for x,y,n in blocks if (y//2+1)*64<=1080),480*12288)
        rows=b''.join(struct.pack('<7i',*( (0,0,0,0,-1,-1,-1) if (y//2+1)*64>1080 else (16,0,16,0,1,1,-1))) for x,y,n in blocks)
        self.assertEqual(compact_spans(blocks,rows,0,480*12288),[])
        with self.assertRaisesRegex(RuntimeError,'bounds'):compact_spans(blocks,rows,480*12288+1,480*12288)
    def test_receipt_compact(self):
        i=7;n=3133440;c=2550*i;p=1536*123;meta=c*28+4*i
        d=dict(partition_motion_gpu=dict(frames=i,searches=2400*i,computed_blocks=c,launches=10*i,active=False,upload_bytes=n*i,download_bytes=c*12,shared_source=True,shared_source_frames=i,shared_source_bytes_avoided=n*i,fractional=dict(frames=i,searches=2400*i,computed_blocks=2400*i,launches=5*i,download_bytes=meta+p,compact_prediction=True,capacity=480*12288,packed_regions=123,prediction_bytes=p,metadata_bytes=meta)),resident_source=dict(uploads=i+1,capacity=n))
        self.assertEqual(verify_motion(d,i,True,True)['motion_download_bytes'],c*12+meta+p)
        d['partition_motion_gpu']['fractional']['prediction_bytes']+=1
        with self.assertRaisesRegex(ValueError,'compact prediction transfer proof'):verify_motion(d,i,True,True)
class Manifest(FileTests):
    def test_compact_requires_shared(self):
        self.c.update(gop=120,route='rolling-motion',batch_score=True,resident_score=True,compact_prediction=True)
        with self.assertRaisesRegex(ValueError,'compact prediction scope'):read_config(self.manifest,self.write())
        self.c['shared_source']=True
        self.assertIs(read_config(self.manifest,self.write())['compact_prediction'],True)
