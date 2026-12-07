"""Offline regeneration of fixed Q208 numeric and normative syntax tables.
No source video, selected coefficient, reconstructed frame or packet inputs."""
import sys,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"research/g06i"))
import encode_cli,adaptive_partition as ap,ac_wire as ac,intra_tx as itx
from inverse_scalar import AC
from dc_wire import dc
assert ac.CDF_SHA256=="306955897927e5e74da97be6d3da5126cda2e73ff96bea542e1aaad4fe6f0b70"
assert hashlib.sha256((ROOT/"research/g06f/f01/partition_cdf.json").read_bytes()).hexdigest()=="6849b4581b5e8c2f5d54617f444bcfbb581b3cd21c8354108b5df04e0faef0ef"
out=["// Generated immutable Q208 tables; no video-dependent data."]
def table(name,vals,typ="int"):
    out.append(f"static constexpr {typ} {name}[]={{")
    for i in range(0,len(vals),32):out.append(",".join(map(str,vals[i:i+32]))+",")
    out.append("};")
for n in (16,32,64):
    table("levels"+str(n),[dc(q,n,208) for q in range(-1023,1024)])
    b=[ac.inverse_basis(n,p,208) for p in ac.scan_for(n)[1:]]
    table("basis"+str(n),[v for x in b for v in x])
    table("norm"+str(n),[sum(v*v for v in x) for x in b],"int64_t")
for n in (32,64):
    for c in range(4):table(f"partition{n}_{c}",ap.T["partition"][str(n)][c],"uint16_t")
    for c in range(3):table(f"depth{n}_{c}",itx.CDF[n][c],"uint16_t")
for c in range(3):table(f"skip{c}",ap.prior.SKIP[c],"uint16_t")
table("ymode",ap.prior.Y,"uint16_t");table("uv64",ap.prior.UV,"uint16_t");table("uv32",ap.T["uv32"],"uint16_t")
for c,cdf in enumerate(ap.T["tx_split"]):table(f"txsplit{c}",cdf,"uint16_t")
out.append("static constexpr double lambda_rd="+(128*(AC[208]/AC[128])**2).hex()+";")
p=ROOT/"native/src/key_assets.inc";p.write_text("\n".join(out)+"\n");print(hashlib.sha256(p.read_bytes()).hexdigest())
