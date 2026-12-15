#!/usr/bin/env python3
"""Explicit bounded physical diagnostic (requires native segment cache patch)."""
from pathlib import Path
import sys
p=Path(sys.argv[1])/"Source/Lib/Codec/motion_estimation.c";s=p.read_text()
a='   const char*d=getenv("R9_ME_DEVICE_TEST_LIMIT");if(d&&*d){'
assert s.count(a)==1
s=s.replace(a,'   const char*d=getenv("R9_ME_DEVICE_TEST_LIMIT");const char*pd=getenv("R9_ME_DEVICE_PHYSICAL_LIMIT");if((d&&*d)||(pd&&*pd)){')
p.write_text(s)
print("R9_PHYSICAL_NATIVE_DIAGNOSTIC_PATCH_OK")
