"""Own one AppImage version probe and its extraction directory through descendant exit."""

import ctypes
import os
from pathlib import Path
import selectors
import shutil
import signal
import subprocess
import sys
import tempfile
import time


def terminate_children():
    # Only this single-threaded subreaper waits on these direct children.
    # An exited child keeps its PID until we reap it on the next iteration.
    for pid in Path("/proc/thread-self/children").read_text().split():
        try:
            os.kill(int(pid), signal.SIGKILL)
        except ProcessLookupError:
            pass


def supervise(binary, control, timeout, limit):
    if ctypes.CDLL(None, use_errno=True).prctl(36, 1, 0, 0, 0) != 0:
        raise OSError(ctypes.get_errno(), "Cannot own version-probe children")
    signal.signal(signal.SIGCHLD, signal.SIG_DFL)
    directory = tempfile.mkdtemp(prefix="logos-wine-probe-")
    child = None
    streams = [bytearray(), bytearray()]
    remaining = limit
    direct = None
    failed = False
    deadline = time.monotonic() + timeout
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(control, selectors.EVENT_READ, None)
            if selector.select(0):
                return 1
            child = subprocess.Popen(
                [binary, "--version"], env=dict(os.environ, TMPDIR=directory),
                stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE, close_fds=True,
            )
            for index, stream in enumerate((child.stdout, child.stderr)):
                selector.register(stream, selectors.EVENT_READ, index)
            while True:
                empty = False
                while True:
                    try:
                        pid, status = os.waitpid(-1, os.WNOHANG)
                    except ChildProcessError:
                        empty = True
                        break
                    if not pid:
                        break
                    code = os.waitstatus_to_exitcode(status)
                    if pid == child.pid:
                        child.returncode = direct = code
                    failed |= code != 0
                if empty and len(selector.get_map()) == 1:
                    break
                if time.monotonic() >= deadline:
                    failed = True
                if failed:
                    terminate_children()
                    if empty:
                        break
                for key, _ in selector.select(.025):
                    if key.data is None:
                        failed = True
                        continue
                    chunk = os.read(key.fd, 65536)
                    if not chunk:
                        selector.unregister(key.fd)
                        key.fileobj.close()
                    elif not failed:
                        remaining -= len(chunk)
                        if remaining < 0:
                            failed = True
                        else:
                            streams[key.data].extend(chunk)
        if failed or direct != 0:
            return 1
        sys.stdout.buffer.write(streams[0])
        sys.stderr.buffer.write(streams[1])
        return 0
    finally:
        if child is not None:
            # Exceptions must not release extraction storage while a helper can use it.
            while True:
                try:
                    pid, _ = os.waitpid(-1, os.WNOHANG)
                except ChildProcessError:
                    break
                if not pid:
                    terminate_children()
                    time.sleep(.025)
        shutil.rmtree(directory)


if __name__ == "__main__":
    sys.exit(supervise(sys.argv[1], int(sys.argv[2]), float(sys.argv[3]), int(sys.argv[4])))
