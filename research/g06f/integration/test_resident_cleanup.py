#!/usr/bin/env python3
"""Focused host-only control for I26-P2-01, not physical GPU fault injection."""
from resident import ResidentInverse
from types import SimpleNamespace
import io
import subprocess
def fail():
    raise OSError("injected pipe close")
def timeout(**kwargs):
    raise subprocess.TimeoutExpired("worker",kwargs["timeout"])
def make(wait,stdin):
    r=ResidentInverse.__new__(ResidentInverse)
    r.closed=False;r.failed=False;r.wait_confirmed=False;r.log=io.BytesIO()
    r.process=SimpleNamespace(stdin=stdin,stdout=io.BytesIO(),wait=wait)
    return r
def main():
    r=make(timeout,SimpleNamespace(close=fail))
    primary=ValueError("original encode failure")
    try:r.abort(primary)
    except ValueError as e:
        assert e is primary and len(e.resident_cleanup_errors)==2
        assert not e.resident_wait_confirmed and not r.closed and r.failed
    else:raise AssertionError("primary suppressed")
    try:r.inverse_batch(1,[])
    except ValueError:pass
    else:raise AssertionError("failed session reusable")
    r=make(lambda **kwargs:0,io.BytesIO())
    primary=RuntimeError("first error")
    try:r.abort(primary)
    except RuntimeError as e:
        assert e is primary and e.resident_wait_confirmed and r.closed and r.failed
        assert not e.resident_cleanup_errors
    else:raise AssertionError("primary suppressed")
    print("PASS primary identity, appended close/wait errors, unconfirmed wait not closed, failed session rejects further work, confirmed wait")
if __name__=="__main__":main()
