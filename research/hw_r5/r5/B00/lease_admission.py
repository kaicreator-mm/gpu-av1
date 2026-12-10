"""Bounded, one-shot exclusive admission before a B00 group starts.

No retry of a started group. The existing lock file and open-file-description
ownership are preserved; a timeout never authorizes benchmark execution.
"""
import fcntl
import signal
import threading
import time

MAX_WAIT_SECONDS = 300


def acquire_shared(stream, seconds=0):
    if type(seconds) is not int or not 0 <= seconds <= MAX_WAIT_SECONDS:
        raise ValueError('shared admission wait bound')
    start = time.monotonic_ns()
    if not seconds:
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return time.monotonic_ns() - start
    if threading.current_thread() is not threading.main_thread():
        raise RuntimeError('bounded admission requires main thread')
    if signal.getitimer(signal.ITIMER_REAL) != (0.0, 0.0):
        raise RuntimeError('existing admission timer')
    old = signal.getsignal(signal.SIGALRM)

    def expired(signum, frame):
        raise TimeoutError('shared admission wait expired before benchmark')

    signal.signal(signal.SIGALRM, expired)
    try:
        signal.setitimer(signal.ITIMER_REAL, seconds)
        fcntl.flock(stream, fcntl.LOCK_EX)
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)
    return time.monotonic_ns() - start
