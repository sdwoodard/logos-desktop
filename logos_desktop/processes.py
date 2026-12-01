"""Own bounded metadata and version-probe process groups through shutdown."""

from contextlib import contextmanager
import os
from pathlib import Path
import selectors
import signal
import subprocess
import sys
import threading
import time


class CaptureError(RuntimeError):
    """An owned process did not complete within its acceptance boundary."""


_owner = threading.local()
_admission = threading.Lock()
_stopping = threading.Event()
_active = {}


@contextmanager
def owned(cancel):
    previous = getattr(_owner, "cancel", None)
    _owner.cancel = cancel
    try:
        yield
    finally:
        _owner.cancel = previous


def cancelled():
    cancel = getattr(_owner, "cancel", None)
    return _stopping.is_set() or (cancel is not None and cancel.is_set())


def appimage_version(binary, *, env, leases, timeout=30, limit=2 * 1024 * 1024):
    """Use a separate reaper so concurrent probes cannot collect each other's children."""
    worker = Path(__file__).with_name("assets") / "appimage_probe.py"
    # A legacy frozen executable is the controller itself. Wheel installs
    # use their own interpreter, including the privately provisioned runtime.
    interpreter = "/usr/bin/python3" if getattr(sys, "frozen", False) else sys.executable
    reader, writer = os.pipe()
    try:
        with _admission:
            if cancelled():
                raise CaptureError("Wine AppImage version probe cancelled")
            process = subprocess.Popen(
                [interpreter, "-IBS", worker, binary, str(reader), str(timeout), str(limit)],
                env=env, pass_fds=(reader, *leases), start_new_session=True, stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            done = _active[process] = threading.Event()
    except BaseException:
        os.close(writer)
        raise
    finally:
        os.close(reader)

    def finish():
        process.wait()
        process.stdout.close()
        process.stderr.close()
        with _admission:
            _active.pop(process, None)
            done.set()

    deadline = time.monotonic() + timeout
    try:
        while True:
            if cancelled() or time.monotonic() >= deadline:
                raise CaptureError("Wine AppImage version probe cancelled or timed out")
            try:
                output, errors = process.communicate(timeout=.1)
            except subprocess.TimeoutExpired:
                continue
            return output, errors, process.returncode
    finally:
        os.close(writer)
        try:
            process.communicate(timeout=2)
        except subprocess.TimeoutExpired:
            # An uninterruptible child may still own files. Leave the worker
            # and its inherited leases alive and keep shutdown aware of it.
            def drain():
                try:
                    process.communicate()
                finally:
                    finish()

            threading.Thread(target=drain, daemon=True).start()
        else:
            finish()


def capture(arguments, *, env, timeout, limit, label, separate=False):
    deadline = time.monotonic() + timeout
    with _admission:
        if cancelled():
            raise CaptureError(f"{label} cancelled")
        try:
            process = subprocess.Popen(arguments, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE if separate else subprocess.STDOUT,
                                       env=env, close_fds=True, start_new_session=True)
        except OSError as error:
            raise CaptureError(f"Could not start {label} ({type(error).__name__})") from None
        done = _active[process] = threading.Event()
    output = bytearray()
    errors = bytearray()
    total = 0
    try:
        with selectors.DefaultSelector() as selector:
            selector.register(process.stdout, selectors.EVENT_READ, output)
            if separate:
                selector.register(process.stderr, selectors.EVENT_READ, errors)
            while selector.get_map():
                if cancelled():
                    raise CaptureError(f"{label} cancelled")
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise CaptureError(f"{label} timed out")
                for key, _ in selector.select(min(remaining, 0.1)):
                    chunk = os.read(key.fileobj.fileno(), 64 * 1024)
                    if not chunk:
                        selector.unregister(key.fileobj)
                        continue
                    key.data.extend(chunk)
                    total += len(chunk)
                    if total > limit:
                        raise CaptureError(f"{label} exceeded its output limit")
        while process.poll() is None:
            if cancelled():
                raise CaptureError(f"{label} cancelled")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise CaptureError(f"{label} timed out")
            try:
                process.wait(timeout=min(0.1, remaining))
            except subprocess.TimeoutExpired:
                continue
        if separate:
            return bytes(output), bytes(errors), process.returncode
        return bytes(output), process.returncode
    except subprocess.SubprocessError as error:
        raise CaptureError(f"{label} did not complete ({type(error).__name__})") from None
    finally:
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
        process.wait()
        process.stdout.close()
        if process.stderr is not None:
            process.stderr.close()
        with _admission:
            _active.pop(process, None)
            done.set()


def shutdown():
    """Keep every metadata/probe supervisor alive until its children are reaped."""
    with _admission:
        _stopping.set()
        pending = list(_active.values())
    deadline = time.monotonic() + 3
    for done in pending:
        if not done.wait(max(0, deadline - time.monotonic())):
            raise CaptureError("Owned metadata or version probe did not stop")


def resume():
    with _admission:
        if not _stopping.is_set():
            return
        if _active:
            raise CaptureError("An owned metadata or version probe is still stopping")
        _stopping.clear()
