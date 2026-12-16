"""The one place every Gemini request goes through: it paces requests, waits out short limits and reports real ones."""

from __future__ import annotations

import logging
import re
import threading
import time
from typing import Any, Callable

import config
from core.stopping import interruptible, pause

logger = logging.getLogger(__name__)

AI_LIMIT_MESSAGE = "Gemini API limit reached"
DEFAULT_MODEL = "gemini-3.8-flash"
# Seconds to wait before each new try when Gemini does not say how long. A per-minute limit clears within these.
LIMIT_WAITS = (15.0, 30.0, 60.0)
# Gemini asking for a longer wait than this is not a per-minute limit.
LONGEST_WAIT = 120.0
BUSY_WAIT = 3.0
BUSY_CODES = (500, 502, 503, 504)

_LIMIT_TEXT = re.compile(r"\b429\b|resource[_ ]exhausted|quota|rate[ -]?limit|too many requests", re.IGNORECASE)
# No number of minutes brings these back: the day's requests are used up, or the key has no allowance at all.
_USED_UP_TEXT = re.compile(r"per[_ -]?day|\bdaily\b|\blimit: 0\b|spend|billing account|prepay|credits", re.IGNORECASE)
_RETRY_AFTER = re.compile(r"retry(?:Delay['\"]?\s*[:=]\s*['\"]?| in )(\d+(?:\.\d+)?)\s*s", re.IGNORECASE)


class AiLimitError(RuntimeError):
    """The user's Gemini key is out of requests for now. The job needs the user, not a profile change."""


def is_ai_limit_error(exc: BaseException) -> bool:
    """Return True when an AI error means "too many requests" or "out of quota" rather than a bad answer."""
    if getattr(exc, "code", None) == 429 or getattr(exc, "status_code", None) == 429:
        return True
    return bool(_LIMIT_TEXT.search(f"{getattr(exc, 'status', '')} {exc}"))


def wait_for_limit(exc: BaseException, attempt: int) -> float | None:
    """Return how long to wait before asking again, or None when waiting will not help."""
    # Gemini words every limit as "exceeded your current quota"; only the details say which one it was.
    text = f"{exc} {getattr(exc, 'details', '')}"
    if attempt >= len(LIMIT_WAITS) or _USED_UP_TEXT.search(_without_advice(text)):
        return None
    told = _RETRY_AFTER.search(text)
    if not told:
        return LIMIT_WAITS[attempt]
    seconds = float(told[1])
    return None if seconds > LONGEST_WAIT else min(seconds + 1, LONGEST_WAIT)


def _without_advice(text: str) -> str:
    """Drop the sentence Gemini adds to every limit error: "check your plan and billing details"."""
    return re.sub(r"please check your plan and billing details", "", text, flags=re.IGNORECASE)


class Gate:
    """Sends requests one at a time and remembers how fast this key may go."""

    def __init__(self) -> None:
        self.on_wait: Callable[[float], None] = lambda _seconds: None
        self.requests = 0  # sent since the last reset, so a run can report what it used
        self._gap = 0.0
        self._last = 0.0
        self._lock = threading.Lock()

    def reset(self) -> None:
        self.requests = 0
        self._gap = 0.0

    def _learn_pace(self, exc: BaseException) -> None:
        """Gemini's refusal says how many requests a minute are allowed. Keep to that from now on."""
        text = str(getattr(exc, "details", "")) + str(exc)
        if not re.search(r"RequestsPerMinute", text):
            return
        allowed = re.search(r"quotaValue['\"]?\s*[:=]\s*['\"]?(\d+)", text)
        if allowed and int(allowed[1]) > 0:
            self._gap = 60 / int(allowed[1])

    def send(
        self,
        client: Any,
        contents: Any,
        model: str = "",
        *,
        in_run: bool = True,
        generation_config: Any = None,
    ) -> str:
        """Return Gemini's reply. `in_run` requests end at once when the user presses Stop.

        Raises AiLimitError when the key is used up, and the original error for anything else.
        """
        wait: Callable[[float], None] = pause if in_run else time.sleep
        limited = busy = 0
        while True:
            with self._lock:
                rest = self._last + self._gap - time.monotonic()
                self._last = max(time.monotonic(), self._last + self._gap)
                self.requests += 1
            if rest > 0:
                wait(rest)

            def ask() -> Any:
                kwargs: dict[str, Any] = {
                    "model": model or config.GEMINI_MODEL or DEFAULT_MODEL,
                    "contents": contents,
                }
                if generation_config is not None:
                    kwargs["config"] = generation_config
                return client.models.generate_content(**kwargs)

            try:
                return ((interruptible(ask) if in_run else ask()).text or "").strip()
            except Exception as exc:
                if is_ai_limit_error(exc):
                    seconds = wait_for_limit(exc, limited)
                    if seconds is None:
                        logger.warning("Gemini limit reached: %s", str(exc)[:300])
                        raise AiLimitError(AI_LIMIT_MESSAGE) from exc
                    limited += 1
                    self._learn_pace(exc)
                    logger.info("Gemini asked to slow down. Trying again in %.0f seconds.", seconds)
                    if in_run:
                        self.on_wait(seconds)
                elif getattr(exc, "code", None) in BUSY_CODES and not busy:
                    busy, seconds = 1, BUSY_WAIT
                    logger.info("Gemini is busy. Trying again in %.0f seconds.", seconds)
                else:
                    raise
            wait(seconds)


GATE = Gate()
