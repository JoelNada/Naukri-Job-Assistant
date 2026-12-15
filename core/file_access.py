"""Sharing files with other programs, and with another copy of this app such as a scheduled run."""

from __future__ import annotations

import logging
import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Callable, Iterator, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


def retry_if_busy(action: Callable[[], T], seconds: float = 3.0) -> T:
    """Run `action`, trying again for a while if antivirus, backup or another copy of the app holds the file.

    Windows refuses to read or replace a file while another program has it open.
    """
    deadline = time.monotonic() + seconds
    while True:
        try:
            return action()
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.02)


def _try_lock(handle: int) -> bool:
    try:
        if sys.platform == "win32":
            import msvcrt

            msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl

            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


@contextmanager
def only_one_process(lock_file: Path, seconds: float = 5.0) -> Iterator[None]:
    """Hold a lock while reading, changing and saving a file, so the window and a scheduled run cannot undo
    each other's changes. The system releases it if the app crashes."""
    lock_file.parent.mkdir(parents=True, exist_ok=True)
    handle = os.open(lock_file, os.O_RDWR | os.O_CREAT)
    try:
        deadline = time.monotonic() + seconds
        while not _try_lock(handle):
            if time.monotonic() >= deadline:
                raise RuntimeError("Another copy of the app is busy with your job history. Try again in a moment.")
            time.sleep(0.01)
        yield
    finally:
        os.close(handle)  # also releases the lock
