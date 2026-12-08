"""Build exact original SM70 score kernels plus device-local selection."""
from pathlib import Path
import hashlib,sys
from nvrtc_driver import compile_kernel
p=Path(__file__).resolve().parent
base=(p/'base-sm70.cu').read_bytes()
assert hashlib.sha256(base).hexdigest()=='f0ad49d4b7a3cbdf7479f2d09d60ba1997631f9e1d352393f56e8f2a0f4b3b42'
Path(sys.argv[1]).write_bytes(compile_kernel(base+(p/'select_best.cu').read_bytes()))
