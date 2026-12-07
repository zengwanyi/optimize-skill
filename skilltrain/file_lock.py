"""Nonblocking process locks, released when the binary file handle closes."""

import errno
import os

if os.name == "nt":
    import msvcrt
else:
    import fcntl


def lock_exclusive(stream):
    """Lock a binary file or raise BlockingIOError if another process owns it."""
    if os.name != "nt":
        fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return
    # Windows byte-range locks need a stable byte and offset in every process.
    stream.seek(0, os.SEEK_END)
    if stream.tell() == 0:
        stream.write(b"\0")
        stream.flush()
    stream.seek(0)
    try:
        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError as error:
        if error.errno in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
            raise BlockingIOError(error.errno, "File is already locked") from error
        raise
