"""Opt-in host preparation refinement; existing resident wave owns execution."""
from contextlib import contextmanager
from unittest.mock import patch
from pathlib import Path
from hashlib import sha256
import importlib
from motion_frontier import prepare
from schedule_portfolio import need

def validator(pin):
    need(type(pin) is dict and set(pin)=={"path","sha256"},"native validator pin")
    p=Path(pin["path"])
    need(p.is_absolute() and p.resolve()==p and sha256(p.read_bytes()).hexdigest()==pin["sha256"],"native validator identity")
    m=importlib.import_module("_r8_sparse_validate")
    need(Path(m.__file__).resolve()==p,"native validator loaded path")
    return m.validate

@contextmanager
def candidate(pin):
    """Bind only the existing deferred resident wave, before first submission."""
    import candidate_scope as scope
    import ac_wire as ac
    fast=validator(pin)
    base=scope.bind_deferred
    def bind(gpu,**kw):
        old=gpu.wave
        need(not kw.get("hybrid",False) and old.generation==0 and old.motion_prepare is prepare
             and old.validate is ac.validate_coeff and old.scan_for is ac.scan_for,"exact resident sparse16 contract")
        provider=base(gpu,**kw)
        gpu.wave.validate=fast
        return provider
    with patch.object(scope,"bind_deferred",bind):
        yield
