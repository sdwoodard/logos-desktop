import ctypes
import fcntl
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import time
import unittest
from unittest.mock import patch

from logos_desktop import processes


class AppImageProbeTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.binary = self.root / "fake.AppImage"
        self.binary.write_text("""#!/usr/bin/python3
import os, sys, time
from pathlib import Path
root = Path(os.environ['TEST_DIR'])
tmp = Path(os.environ['TMPDIR'])
(tmp / 'needed').touch()
if not os.fork():
    os.setsid()
    os.close(1)
    os.close(2)
    (root / 'helper').write_text(str(os.getpid()))
    while not (root / 'release').exists():
        time.sleep(.01)
    (root / 'observed').write_text(str(tmp))
    os._exit(7 if not (tmp / 'needed').is_file() else int(os.environ.get('EXIT', '0')))
print('wine-11.0')
""")
        self.binary.chmod(0o700)
        processes.resume()

    def call(self, root, **kwargs):
        env = dict(os.environ, TEST_DIR=str(root), EXIT=kwargs.pop("exit", "0"))
        return processes.appimage_version(self.binary, env=env, leases=(), **kwargs)

    def test_holds_directory_until_detached_exit_and_checks_status(self):
        subreaper = ctypes.c_int()
        libc = ctypes.CDLL(None)
        self.assertEqual(libc.prctl(37, ctypes.byref(subreaper), 0, 0, 0), 0)
        previous = subreaper.value
        for code in ("0", "7"):
            with self.subTest(code=code):
                work = self.root / code
                work.mkdir()
                def release():
                    deadline = time.monotonic() + 3
                    while not (work / "helper").exists() and time.monotonic() < deadline:
                        time.sleep(.01)
                    time.sleep(.15)
                    (work / "release").touch()
                thread = threading.Thread(target=release)
                thread.start()
                try:
                    out, _, status = self.call(work, timeout=4, exit=code)
                finally:
                    thread.join()
                self.assertEqual(status == 0, code == "0")
                self.assertEqual(out, b"wine-11.0\n" if code == "0" else b"")
                self.assertFalse(Path((work / "observed").read_text()).exists())
        self.assertEqual(libc.prctl(37, ctypes.byref(subreaper), 0, 0, 0), 0)
        self.assertEqual(subreaper.value, previous)

    def test_cancel_after_eof_does_not_collect_another_probe(self):
        other = self.root / "other"
        other.mkdir()
        cancel = threading.Event()
        results = []
        errors = []
        def run(root, event):
            try:
                with processes.owned(event):
                    results.append(self.call(root, timeout=5))
            except processes.CaptureError as error:
                errors.append(str(error))
        threads = [threading.Thread(target=run, args=(self.root, cancel)),
                   threading.Thread(target=run, args=(other, threading.Event()))]
        for thread in threads:
            thread.start()
        try:
            deadline = time.monotonic() + 3
            while not all((r / "helper").exists() for r in (self.root, other)):
                self.assertLess(time.monotonic(), deadline)
                time.sleep(.02)
            cancel.set()
            threads[0].join(3)
            self.assertFalse(threads[0].is_alive())
            self.assertFalse(Path("/proc", (self.root / "helper").read_text()).exists())
            self.assertTrue(threads[1].is_alive())
        finally:
            (other / "release").touch()
            for thread in threads:
                thread.join(6)
        self.assertEqual(len(errors), 1)
        self.assertEqual(results, [(b"wine-11.0\n", b"", 0)])

    def test_worker_keeps_artifact_lock_after_caller_drops_its_copy(self):
        worker = Path(processes.__file__).with_name("assets") / "appimage_probe.py"
        reader, writer = os.pipe()
        with (self.root / "usage.lock").open("wb") as lease:
            fcntl.flock(lease, fcntl.LOCK_SH)
            process = subprocess.Popen(
                [sys.executable, "-IBS", worker, self.binary, str(reader), "5", "2048"],
                pass_fds=(reader, lease.fileno()), env=dict(os.environ, TEST_DIR=str(self.root)),
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
        os.close(reader)
        with (self.root / "usage.lock").open("rb") as candidate:
            try:
                deadline = time.monotonic() + 3
                while not (self.root / "helper").exists():
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(.01)
                with self.assertRaises(BlockingIOError):
                    fcntl.flock(candidate, fcntl.LOCK_EX | fcntl.LOCK_NB)
            finally:
                os.close(writer)
                process.communicate(timeout=3)
            self.assertNotEqual(process.returncode, 0)
            self.assertFalse(Path("/proc", (self.root / "helper").read_text()).exists())
            fcntl.flock(candidate, fcntl.LOCK_EX | fcntl.LOCK_NB)

    def test_supervisor_uses_provisioned_controller_interpreter(self):
        private = self.root / "private-python"
        private.write_text('#!/bin/sh\n: > "$TEST_DIR/interpreter-used"\nexec "$INTERPRETER" "$@"\n')
        private.chmod(0o700)
        self.binary.write_text("#!/bin/sh\nprintf 'wine-11.0\\n'\n")
        with patch.dict(os.environ, INTERPRETER=sys.executable), patch.object(sys, "executable", str(private)):
            self.assertEqual(self.call(self.root), (b"wine-11.0\n", b"", 0))
        self.assertTrue((self.root / "interpreter-used").is_file())

    def test_timeout_output_overflow_and_launch_failure(self):
        with self.assertRaises(processes.CaptureError):
            self.call(self.root, timeout=.6)
        self.assertFalse(Path("/proc", (self.root / "helper").read_text()).exists())
        self.binary.write_text("#!/bin/sh\nprintf '1234'; printf '5678' >&2\n")
        out, _, status = self.call(self.root, limit=7)
        self.assertNotEqual(status, 0)
        self.assertEqual(out, b"")
        self.binary.unlink()
        self.assertNotEqual(self.call(self.root)[2], 0)

    def test_abrupt_controller_exit_settles_only_its_detached_helper(self):
        program = """
import os, sys, threading, time
from pathlib import Path
from logos_desktop import processes
root = Path(os.environ["TEST_DIR"])
def disappear():
    while not (root / "helper").exists():
        time.sleep(.01)
    os._exit(71)
threading.Thread(target=disappear, daemon=True).start()
processes.appimage_version(sys.argv[1], env=os.environ.copy(), leases=(), timeout=5)
"""
        environment = dict(os.environ, TEST_DIR=str(self.root), TMPDIR=str(self.root))
        result = subprocess.run([sys.executable, "-c", program, self.binary], env=environment,
                                stdin=subprocess.DEVNULL, timeout=6, check=False)
        self.assertEqual(result.returncode, 71)
        helper = Path("/proc", (self.root / "helper").read_text())
        deadline = time.monotonic() + 3
        while helper.exists() or list(self.root.glob("logos-wine-probe-*")):
            self.assertLess(time.monotonic(), deadline)
            time.sleep(.02)
