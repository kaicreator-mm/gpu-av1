"""Opt-in host preparation refinement within the existing native cost scope."""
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
    """Preserve the inherited cost-scope validation identity and accounting.

    Enter original cost scope first; it binds the selected Q modules and
    device wave to its existing native validator. Replace only the tuple
    implementation behind that checked callback. Lists, unsupported input
    types and every other cost/entropy function use the inherited bridge.
    """
    import persistent_cost as cost
    import ac_wire as ac
    fast=validator(pin)
    base=cost.cost_scope
    @contextmanager
    def bind(cost_pin,encoder,device=None):
        need(device is not None and device.motion_trials and device.wave.generation==0
             and device.wave.motion_prepare is prepare and device.wave.validate is ac.validate_coeff
             and device.wave.scan_for is ac.scan_for,"exact resident sparse16 contract")
        need(cost_pin is not None,"existing native cost provider required")
        with base(cost_pin,encoder,device) as provider:
            need(provider is not None and provider.bridge is not None
                 and hasattr(provider.bridge,"validate_coeff")
                 and device.wave.validate is ac.validate_coeff,"native cost scope binding")
            original=provider.bridge.validate_coeff
            def validate(v,n):
                if type(v) is tuple and type(n) is int and n in (16,32,64):
                    return fast(v,n)
                return original(v,n)
            # The original checked callback retains counters and poison behavior.
            with patch.object(provider.bridge,"validate_coeff",validate):
                yield provider
    with patch.object(cost,"cost_scope",bind):
        yield
