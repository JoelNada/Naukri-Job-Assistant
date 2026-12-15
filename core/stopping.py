"""Lets the Stop button interrupt a run in the middle of a job, not only between jobs."""

from __future__ import annotations

import threading
from typing import Any, Callable, TypeVar

T = TypeVar("T")

STOP = threading.Event()


class RunStopped(BaseException):
    """The user pressed Stop. Not an Exception, so code that tolerates page errors cannot swallow it."""


def check_stop() -> None:
    if STOP.is_set():
        raise RunStopped


def pause(seconds: float) -> None:
    """Sleep, unless the user presses Stop."""
    if STOP.wait(seconds):
        raise RunStopped


def interruptible(action: Callable[[], T]) -> T:
    """Wait for a slow call, such as a question to the AI, but abandon it if the user presses Stop."""
    result: list[Any] = []
    error: list[Exception] = []
    done = threading.Event()

    def work() -> None:
        try:
            result.append(action())
        except Exception as exc:
            error.append(exc)
        finally:
            done.set()

    check_stop()
    threading.Thread(target=work, daemon=True).start()
    while not done.wait(0.1):
        check_stop()
    if error:
        raise error[0]
    return result[0]
