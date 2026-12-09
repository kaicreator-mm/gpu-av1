"""Compile compact inverse with existing SM70 NVRTC driver."""
import importlib.util
import pathlib
import sys
root=pathlib.Path(__file__).resolve().parents[4]
spec=importlib.util.spec_from_file_location('nvrtc_driver',root/'research/hw_r5/tasks/S05/device-chain/nvrtc_driver.py')
module=importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
paths=[root/'research/g06e/inverse.cu',root/'native/modules/codec-av1/physical/include/gav1/compact_inverse_wire.hpp',pathlib.Path(__file__).with_name('compact_inverse.cu')]
pathlib.Path(sys.argv[1]).write_bytes(module.compile_kernel(b'\n'.join(p.read_bytes() for p in paths)))
