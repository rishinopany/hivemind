"""The HiveMind write lock: one `hive` writer at a time across every session on the host."""

import contextlib
import fcntl
import os
import time

from . import output
from .common import HiveError

LOCK_NAME = ".hive.lock"
TIMEOUT_S = 10.0


@contextlib.contextmanager
def hive_lock(hive_root, timeout=None):
    """Hold an exclusive flock on <root>/.hive.lock; HiveError (exit 5, naming the holder's PID) after the timeout."""
    timeout = TIMEOUT_S if timeout is None else timeout
    path = os.path.join(hive_root, LOCK_NAME)
    # A preview writes nothing: it waits on an existing lock file opened read-only and never creates one.
    if output.DRY_RUN and not os.path.isfile(path):
        yield
        return
    try:
        fd = os.open(path, os.O_RDONLY if output.DRY_RUN else os.O_RDWR | os.O_CREAT, 0o644)
    except OSError as e:
        # flock needs no write access, so an existing lock file under a read-only mount (a sandbox that
        # can write only the spec dir) or with read-only mode still serializes writers.
        try:
            fd = os.open(path, os.O_RDONLY)
        except OSError:
            raise HiveError("%s: %s" % (path, e.strerror), 1, "ls -l %s" % path)
    try:
        deadline = time.monotonic() + timeout
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    with open(path, encoding="utf-8", errors="replace") as f:
                        pid = f.read().strip() or "?"
                    raise HiveError("another hive process (PID %s) holds %s; gave up after %gs" % (pid, path, timeout),
                                    5, "ps -p %s  # rerun the command once it exits" % pid)
                time.sleep(0.05)
        try:
            os.ftruncate(fd, 0)
            os.pwrite(fd, b"%d\n" % os.getpid(), 0)
        except OSError:
            pass  # a read-only lock file (or a preview's read-only open) still locks; it cannot name its holder
        yield
    finally:
        os.close(fd)
