"""Reproduce the pinned Python 3.12 reference Q15 rate LUT as hex doubles."""
import sys,struct,hashlib
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"g06i"))
import encode_cli
import adaptive_partition as ap
assert sys.version_info[:3]==(3,12,3)
values=ap.RATE_BITS[1:]
assert len(values)==32768
data=b"".join(struct.pack("<d",v) for v in values)
digest=hashlib.sha256(data).hexdigest()
assert digest=="8a4ce5a9bc8fc4726b040e2f6f31a1ac2c830981d769663434e851560ca9e076","reference rate LUT differs"
print("rate_bits_binary64_sha256",digest)
text="// Generated from pinned adaptive_partition.RATE_BITS, Python 3.12.3.\n"
text+="0.0,\n"
for i in range(0,len(values),4):text+=", ".join(x.hex() for x in values[i:i+4])+",\n"
target=ROOT.parent/"native/src/rate_bits.inc"
target.write_text(text)
