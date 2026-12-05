"""Extract only additional rows needed by the DC-intra 64/32 partition profile."""
import argparse,json
from pathlib import Path
from extract_cdf_tables import SPEC_COMMIT,SPEC_BLOBS,git_blob_sha1,parse_c_array,cdf
def extract(spec):
    texts={}
    for name,digest in SPEC_BLOBS.items():
        raw=(spec/name).read_bytes()
        if git_blob_sha1(raw)!=digest:raise ValueError("spec blob mismatch "+name)
        texts[name]=raw.decode()
    def table(name):return parse_c_array(texts["10.additional.tables.md"],name)
    skip=table("Default_Txb_Skip_Cdf")[3]
    eob=table("Default_Eob_Pt_256_Cdf")[3]
    extra=table("Default_Eob_Extra_Cdf")[3][2]
    base_eob=table("Default_Coeff_Base_Eob_Cdf")[3][2]
    base=table("Default_Coeff_Base_Cdf")[3][2]
    br=table("Default_Coeff_Br_Cdf")[3][2]
    uv=table("Default_Uv_Mode_Cfl_Allowed_Cdf")
    offsets=parse_c_array(texts["09.parsing.process.md"],"Coeff_Base_Ctx_Offset")
    return dict(schema="gpu-av1-partition-cdf-v1",spec_commit=SPEC_COMMIT,spec_blob_sha1=SPEC_BLOBS,
        partition={str(n):[cdf(row) for row in table("Default_Partition_W"+str(n)+"_Cdf")] for n in (32,64)},
        tx_split=[cdf(row) for row in table("Default_Txfm_Split_Cdf")],
        y32_sub_skip={str(i):cdf(skip[3][i]) for i in range(1,7)},
        y16_sub_skip={str(i):cdf(skip[2][i]) for i in range(1,7)},
        y16_eob=cdf(eob[0][0]),y16_extra={str(i):cdf(extra[0][i]) for i in range(3)},
        y16_base_eob={str(i):cdf(row) for i,row in enumerate(base_eob[0])},
        y16_base={str(i):cdf(row) for i,row in enumerate(base[0])},
        y16_br={str(i):cdf(row) for i,row in enumerate(br[0])},
        inter_tx16=cdf(table("Default_Inter_Tx_Type_Set3_Cdf")[2]),
        inter_tx32=cdf(table("Default_Inter_Tx_Type_Set3_Cdf")[3]),uv32=cdf(uv[0]),y32_skip=cdf(skip[3][0]),
        uv16_skip={str(i):cdf(skip[2][i]) for i in (7,8,9)},
        uv16_eob=cdf(eob[1][0]),
        uv16_extra={str(i):cdf(extra[1][i]) for i in range(3)},
        uv16_base_eob={str(i):cdf(row) for i,row in enumerate(base_eob[1])},
        uv16_base={str(i):cdf(row) for i,row in enumerate(base[1])},
        uv16_br={str(i):cdf(row) for i,row in enumerate(br[1])},
        offset16=offsets[2])
def main():
    p=argparse.ArgumentParser();p.add_argument("--spec-dir",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();a.output.write_text(json.dumps(extract(a.spec_dir),sort_keys=True,separators=(",",":"))+"\n")
if __name__=="__main__":main()
