import fcntl
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from lease_admission import acquire_shared


class AdmissionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'lease.lock'

    def test_immediate_and_exclusive(self):
        with self.path.open('a') as a, self.path.open('a') as b:
            self.assertGreaterEqual(acquire_shared(a), 0)
            with self.assertRaises(BlockingIOError):
                acquire_shared(b)
        with self.path.open('a') as a:
            self.assertGreaterEqual(acquire_shared(a), 0)

    def test_real_contention_timeout(self):
        old = signal.getsignal(signal.SIGALRM)
        with self.path.open('a') as a, self.path.open('a') as b:
            acquire_shared(a)
            with self.assertRaisesRegex(TimeoutError, 'before benchmark'):
                acquire_shared(b, 1)
            self.assertEqual(signal.getsignal(signal.SIGALRM), old)
            self.assertEqual(signal.getitimer(signal.ITIMER_REAL), (0.0, 0.0))
            with self.assertRaises(BlockingIOError):
                acquire_shared(b)

    def test_wait_for_real_release(self):
        code = ('import fcntl,sys,time; f=open(sys.argv[1],"a"); '
                'fcntl.flock(f,fcntl.LOCK_EX); print("LOCKED",flush=True); time.sleep(0.2)')
        with subprocess.Popen([sys.executable, '-c', code, str(self.path)],
                              stdout=subprocess.PIPE, text=True) as child:
            self.assertEqual(child.stdout.readline().strip(), 'LOCKED')
            with self.path.open('a') as a:
                self.assertGreater(acquire_shared(a, 2), 0)
                with self.path.open('a') as b:
                    with self.assertRaises(BlockingIOError):
                        acquire_shared(b)
            self.assertEqual(child.wait(timeout=2), 0)

    def test_invalid_bounds(self):
        with self.path.open('a') as a:
            for seconds in (-1, 301, True, 1.5):
                with self.assertRaises(ValueError):
                    acquire_shared(a, seconds)

    def test_existing_timer_not_overwritten(self):
        old = signal.getsignal(signal.SIGALRM)
        signal.signal(signal.SIGALRM, lambda *_: None)
        signal.setitimer(signal.ITIMER_REAL, 30)
        try:
            with self.path.open('a') as a:
                with self.assertRaisesRegex(RuntimeError, 'existing admission timer'):
                    acquire_shared(a, 1)
            self.assertGreater(signal.getitimer(signal.ITIMER_REAL)[0], 0)
        finally:
            signal.setitimer(signal.ITIMER_REAL, 0)
            signal.signal(signal.SIGALRM, old)

    def test_non_main_thread_rejected(self):
        errors = []
        def worker():
            with self.path.open('a') as a:
                try:
                    acquire_shared(a, 1)
                except RuntimeError as exc:
                    errors.append(str(exc))
        t = threading.Thread(target=worker)
        t.start(); t.join()
        self.assertEqual(errors, ['bounded admission requires main thread'])


if __name__ == '__main__':
    unittest.main()
