"""Compile the integrated SM70 numeric chain using the existing pinned NVRTC helper."""
import importlib.util,pathlib,sys
root=pathlib.Path(__file__).resolve().parents[4]
spec=importlib.util.spec_from_file_location("driver",root/"research/hw_r5/tasks/S05/device-chain/nvrtc_driver.py")
m=importlib.util.module_from_spec(spec);spec.loader.exec_module(m)
paths=[root/"research/g06e/inverse.cu",root/"native/modules/codec-av1/physical/include/gav1/compact_inverse_wire.hpp",*[pathlib.Path(__file__).with_name(p) for p in ("compact_inverse.cu","resident-prepare-sm70.cu","resident-chain-sm70.cu")]]
pathlib.Path(sys.argv[1]).write_bytes(m.compile_kernel(b"\n".join(p.read_bytes() for p in paths)))
