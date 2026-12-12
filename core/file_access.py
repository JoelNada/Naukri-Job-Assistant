"""Windows refuses to read or replace a file while another program has it open."""

from __future__ import annotations

import time
from typing import Callable, TypeVar

T = TypeVar("T")


def retry_if_busy(action: Callable[[], T], seconds: float = 3.0) -> T:
    """Run `action`, trying again for a while if antivirus, backup or another copy of the app holds the file."""
    deadline = time.monotonic() + seconds
    while True:
        try:
            return action()
        except PermissionError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.02)
