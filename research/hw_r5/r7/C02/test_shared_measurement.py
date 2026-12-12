import json,os,unittest
from pathlib import Path
from measurement import project
from capacity_choice import observation,select

class Tests(unittest.TestCase):
    def test_actual_shared_measurement(self):
        root=Path(os.environ["R7_HISTORY_ROOT"]);m=root/"a01-runtime-g1/current-manifests";r=root/"a01-physical-g1"
        pins=[("A","bf9aeb999da16c8ad62446cd979ff3b0593b05601c35ed892f7a18b9a8e4bcff","BBB360-04-A","36104300c5fc1029deacd2727a5a5f1e6a461e471ec8661c06377c90b178d972","9bc3a6a8985372ab034f7ba5449a07a9de362cd9955c1d76b7cb8093d130475f"),
              ("B","1db4f281678aaff840001307421c8b5e2d180d2de04ab8c7ecc95c61f146cfac","BBB360-03-B","ad0939825d064ed547dff4e930300230f046ccee2fdc8f9a8063c0c54260f9d2","a9cd929e448ad480b5af7139a823f5dc7b43ffb79392787dbd24d40d50929d08")]
        rows=[]
        for a,mp,name,rp,canonical in pins:
            receipt=r/name/"receipt.json"
            measure=project(json.loads(receipt.read_text()),canonical)
            row=observation(m/f"BBB360-{a}.json",mp,receipt,rp,measurement=measure)
            self.assertEqual(row["measurement_schema"],"r7.measurement.v1");rows.append(row)
            with self.assertRaises(ValueError):
                observation(m/f"BBB360-{a}.json",mp,receipt,rp,measurement=dict(measure,service_fps=10))
        result=select(rows,idle=True,available_host=60<<30,free_device=15<<30,cpu_lanes=3,baseline_sessions=2)
        self.assertEqual(result["sessions"],3)
        print("shared_measurement_capacity",result,flush=True)
if __name__=="__main__":unittest.main()
