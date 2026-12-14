"""Compile the archived R8 SM70 source with the inherited NVRTC driver."""
import importlib.util, pathlib, sys, hashlib
root=pathlib.Path(__file__).resolve().parents[4]
source=pathlib.Path(__file__).with_name("extended-q.cu")
spec=importlib.util.spec_from_file_location("nvrtc_driver",root/"research/hw_r5/tasks/S05/device-chain/nvrtc_driver.py")
driver=importlib.util.module_from_spec(spec);spec.loader.exec_module(driver)
data=source.read_bytes()
assert hashlib.sha256(data).hexdigest()=="ac72ab360105eb94bbf85eda6c199d200b5df1d068b99479e499077066b12db5"
with pathlib.Path(sys.argv[1]).open("xb") as f:f.write(driver.compile_kernel(data))
