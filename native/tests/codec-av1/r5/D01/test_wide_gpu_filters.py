import unittest
from types import SimpleNamespace
from wide_gpu_filters import provider_type,verify_device,specialized_source
from wide_filters import FRAME
from test_wide_reference import pad

class Poison:
    def __init__(self):self.failed=False
    def poison(self):self.failed=True

class Base:
    def __init__(self,owner):
        self.owner=owner;self.chain_enabled=True;self.chain=None;self.publication=None

class Tests(unittest.TestCase):
    def test_visible_publication_only(self):
        o=SimpleNamespace(geometry=(1920,1088),failed=False,transaction=Poison(),wave=Poison())
        p=provider_type(Base,int,pad)(o);x=bytes(FRAME)
        p.publication=(1,x);p.admit_publication(1,pad(x,None))
        with self.assertRaisesRegex(ValueError,'publication binding'):p.admit_publication(1,pad(bytes([1])*FRAME,None))
        self.assertTrue(o.failed and o.transaction.failed and o.wave.failed)
    def test_policy_source_drift(self):
        with self.assertRaisesRegex(ValueError,'upstream drift'):specialized_source(b'not the pinned source')
    def test_terminal_metrics(self):
        n=4;f=dict(chain_enabled=True,chain_frames=n,calls=dict(deblock=n,cdef=n),chain_active=False,publication_pending=False,
            reused_uploads=n,saved_upload_bytes=n*FRAME,upload_bytes=n*(FRAME+2550),download_bytes=2*n*FRAME,launches=100,stage_waits=2*n)
        r=dict(loop_filters=f,context_destroyed=True,cleanup_errors=[])
        self.assertEqual(verify_device(r,n)['saved_h2d'],n*FRAME)
        f['upload_bytes']+=1
        with self.assertRaisesRegex(ValueError,'terminal proof'):verify_device(r,n)
if __name__=='__main__':unittest.main()
