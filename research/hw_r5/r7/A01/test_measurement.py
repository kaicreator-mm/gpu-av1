import copy, unittest
from measurement import project,digest,paired
class Test(unittest.TestCase):
    def setUp(self):
        self.r=dict(status="SCOPED_A01_INVOCATION_RECEIPT",dual_decode_exact=True,resource_pass=True,released=True,frames=2,encode_merge_ns=100,service_ns=200,telemetry=dict(sampled_not_sm_occupancy=True,mean_active_gpu_percent=20,cpu_admitted_capacity_fraction=.8),workers=[dict(score_event_timing=dict(count=1),score_provider=dict(launches=2,upload_bytes=3,download_bytes=4),motion=dict(motion_upload_bytes=5,motion_download_bytes=6))],score_timing=dict(waves=1,wait_host_api_sum_ns=7,score_device_event_sum_ns=8),source_sha256="source",manifest="manifest",gpu_peak_bytes=9,payload_bytes=10,y_psnr=30,ivf_sha256="ivf",recon_sha256="recon",host_swap_in_pages=0,host_swap_out_pages=0,unknown={})
    def test_projection(self):
        p=project(self.r,digest(self.r))
        self.assertEqual(p["score_waves"],1)
        self.assertIsNone(p["unknown"]["physical_dma_duration"]["value"])
        self.assertFalse(p["formal_authority"])
        self.assertEqual(paired(p,p)["encode_ratio"],1)
    def test_invalid(self):
        for k,v in [("frames",0),("released",False),("service_ns",1),("gpu_peak_bytes",-1)]:
            r=copy.deepcopy(self.r);r[k]=v
            with self.assertRaises(ValueError):project(r,digest(r))
        with self.assertRaises(ValueError):project(self.r,"wrong")
        r=copy.deepcopy(self.r);r["score_timing"]["waves"]=2
        with self.assertRaises(ValueError):project(r,digest(r))
if __name__=="__main__":unittest.main()
