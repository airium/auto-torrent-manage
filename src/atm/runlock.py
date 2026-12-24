"""Serialize concurrent passes for a client, including previews."""

import hashlib
import os
import stat
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit


def client_key(host):
    url = urlsplit(host)
    port = url.port or (443 if url.scheme == "https" else 80)
    return "%s:%d" % (url.hostname or host, port)


@contextmanager
def client_lock(host):
    # No stale PID files. Keep the inode so a waiter cannot race a new lock.
    if os.name != "posix":
        yield True
        return
    import fcntl

    key = hashlib.sha256(client_key(host).encode()).hexdigest()
    folder = Path(tempfile.gettempdir()) / ("atm-%d" % os.getuid())
    folder.mkdir(mode=0o700, exist_ok=True)
    info = folder.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise ValueError("Unsafe lock directory: %s" % folder)
    fd = os.open(folder / key, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True
    finally:
        os.close(fd)
