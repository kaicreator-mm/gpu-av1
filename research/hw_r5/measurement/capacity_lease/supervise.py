"""CPU prototype supervisor. Requires isolated test paths, not production admission.

Launch one owned child in a dedicated process group; monitor with bounded polling.
A real service must additionally guarantee cgroup drain (the lease does so via
the host adapter). Escaped descendants cause retained reservation, not false release.
"""
import os
import signal
import subprocess
import time
from capacity_lease import need

def stop_group(p,grace):
    # Only this freshly created group, never a tenant PID from telemetry.
    # The leader is not reaped before the first signal on a running child.
    try:os.killpg(p.pid,signal.SIGTERM)
    except ProcessLookupError:pass
    try:p.wait(timeout=grace)
    except subprocess.TimeoutExpired:pass
    # Descendants may remain after the leader exits. Kill only the same group.
    try:os.killpg(p.pid,signal.SIGKILL)
    except ProcessLookupError:pass
    p.wait(timeout=grace)

def supervise(lease,argv,*,timeout=30,poll=.25,grace=2,env=None):
    need(type(argv) is list and argv and all(type(x) is str and x for x in argv),'explicit argv')
    need(0<timeout<=3600 and .05<=poll<=5 and .1<=grace<=5,'bounded execution')
    with lease.hold():
        lease.monitor()
        start=time.monotonic()
        p=subprocess.Popen(argv,start_new_session=True,env=env)
        try:
            while True:
                rc=p.poll()
                lease.monitor()
                if rc is not None:
                    need(rc==0,'owned child failed')
                    # A dedicated leaf cgroup drain will reject surviving children.
                    return dict(exit_code=rc,elapsed_seconds=time.monotonic()-start,mode='SHARED_DEVELOPMENT',formal_authority=False)
                if time.monotonic()-start>=timeout:raise TimeoutError('owned workload timeout')
                time.sleep(poll)
        except BaseException:
            stop_group(p,grace)
            raise
