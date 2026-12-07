"""Export immutable key-frame coefficient CDFs from the exact reference.
Only needed for asset regeneration, not C++ compilation or execution."""
import hashlib,sys
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path[:0]=[str(ROOT/"research/hw_r3"),str(ROOT/"research/g06i")]
from test_native_rate import profile,compile_profile,ap,ac
assert ac.CDF_SHA256=="306955897927e5e74da97be6d3da5126cda2e73ff96bea542e1aaad4fe6f0b70"
assert hashlib.sha256((ROOT/"research/g06f/f01/partition_cdf.json").read_bytes()).hexdigest()=="6849b4581b5e8c2f5d54617f444bcfbb581b3cd21c8354108b5df04e0faef0ef"
# family indices: y64,y32,uv32,uv16,split y32.
rows=[];values=[];records=[]
for family,(tx,p,split,skips) in enumerate(((64,0,False,[0]),(32,0,False,[0]),(32,1,False,[7,8,9]),(16,1,False,[7,8,9]),(32,0,True,list(range(1,7))),(32,0,False,[0]),(32,0,True,list(range(1,7))),(16,0,True,list(range(1,7))))):
    for skip in skips:
        for sign in range(3):
            if family==7:
                t=ap.T
                prof=dict(size=16,skip_ctx=skip,skip_cdf=t["y16_sub_skip"][str(skip)],sign_ctx=sign,eob=t["y16_eob"],extra=t["y16_extra"],base_eob=t["y16_base_eob"],base=t["y16_base"],br=t["y16_br"],offset=t["offset16"],tx_type_cdf=t["inter_tx16"])
            else:prof=ap.profile(tx,p,[(0,0)],[(0,0)],family>=5)
            prof["skip_ctx"]=skip;prof["sign_ctx"]=sign
            if split and family!=7:prof["skip_cdf"]=ap.T["y32_sub_skip"][str(skip)]
            elif p:prof["skip_cdf"]=ap.T["uv16_skip"][str(skip)] if tx==16 else ac.CDF["txb_skip"]["uv_ctx"+str(skip)]
            z=compile_profile(profile(p,prof))
            offset=len(rows);start=len(values)
            for f in range(12):
                for c in range(42):
                    e=z.entry[f][c]
                    if e.count:rows.append((f,c,e.offset,e.count))
            values.extend(z.widths[:z.width_count])
            records.append((family,skip,sign,z.inter,offset,len(rows)-offset,start,z.width_count))
out=["// Generated from pinned normative reference CDF assets; do not edit.",
     "static constexpr uint16_t widths[]={"]
for i in range(0,len(values),24):out.append(",".join(map(str,values[i:i+24]))+",")
out+=["};","static constexpr Row rows[]={"]+[("{"+",".join(map(str,r))+"},") for r in rows]+["};","static constexpr Record records[]={"]+[("{"+",".join(map(str,r))+"},") for r in records]+["};"]
target=ROOT/"native/src/key_profiles.inc";target.write_text("\n".join(out)+"\n")
print("profiles",len(records),"rows",len(rows),"widths",len(values),"sha256",hashlib.sha256(target.read_bytes()).hexdigest())
