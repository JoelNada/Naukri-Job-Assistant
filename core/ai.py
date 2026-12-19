"""The one place every Gemini request goes through: it paces requests, waits out short limits and reports real ones."""

from __future__ import annotations

import json
import logging
import re
import threading
import time
import urllib.error
import urllib.request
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
    """The user's AI key is out of requests for now. The job needs the user, not a profile change."""


def _fallback_target() -> tuple[str, str, str, str] | None:
    """Return (provider, base_url, model, api_key) if a backup AI provider is usable, else None."""
    provider = str(getattr(config, "AI_FALLBACK_PROVIDER", "none") or "none").strip().lower()
    if provider == "none" or provider not in config.AI_FALLBACK_PROVIDERS:
        return None
    preset = config.AI_FALLBACK_PROVIDERS[provider]
    base_url = (str(getattr(config, "AI_FALLBACK_BASE_URL", "") or "").strip() or preset["base_url"]).rstrip("/")
    model = str(getattr(config, "AI_FALLBACK_MODEL", "") or "").strip() or preset["default_model"]
    api_key = str(getattr(config, "AI_FALLBACK_API_KEY", "") or "").strip()
    if not base_url or not model:
        return None
    if provider != "ollama" and not api_key:
        return None
    return provider, base_url, model, api_key


def fallback_configured() -> bool:
    """Return True when a backup OpenAI-compatible AI provider (Groq, OpenRouter, OpenAI, Ollama) is configured."""
    return _fallback_target() is not None


def has_any_ai() -> bool:
    """Return True when either Gemini or a configured backup AI provider is available."""
    return bool(str(getattr(config, "GEMINI_API_KEY", "") or "").strip()) or fallback_configured()


def send_openai_compatible(prompt: str, *, base_url: str, model: str, api_key: str = "") -> str:
    """Send a single text prompt to an OpenAI-compatible /chat/completions endpoint."""
    url = f"{base_url.rstrip('/')}/chat/completions"
    payload = json.dumps(
        {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "temperature": 0.2,
        }
    ).encode("utf-8")
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"
    req = urllib.request.Request(url, data=payload, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            body = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = exc.read().decode("utf-8", errors="replace")[:300]
        except Exception:
            pass
        if exc.code == 429:
            raise AiLimitError(f"Backup AI rate limit reached (HTTP 429): {detail}") from exc
        raise RuntimeError(f"Backup AI returned HTTP {exc.code}: {detail}") from exc
    choices = body.get("choices") if isinstance(body, dict) else None
    if not choices or not isinstance(choices, list):
        raise RuntimeError("Backup AI returned an unexpected response.")
    message = choices[0].get("message") if isinstance(choices[0], dict) else None
    content = message.get("content") if isinstance(message, dict) else ""
    return str(content or "").strip()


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

    def _send_fallback(self, contents: Any, *, in_run: bool) -> str | None:
        target = _fallback_target()
        if target is None or not isinstance(contents, str):
            return None
        provider, base_url, fb_model, api_key = target
        logger.info("Using backup AI provider '%s' (%s).", provider, fb_model)

        def ask_fb() -> str:
            return send_openai_compatible(contents, base_url=base_url, model=fb_model, api_key=api_key)

        return interruptible(ask_fb) if in_run else ask_fb()

    def send(self, client: Any, contents: Any, model: str = "", *, in_run: bool = True) -> str:
        """Return the AI reply. `in_run` requests end at once when the user presses Stop.

        Automatically falls back to the configured backup OpenAI-compatible provider when Gemini
        is unconfigured or hits its quota limit. Raises AiLimitError when no AI capacity remains.
        """
        if client is None:
            with self._lock:
                self.requests += 1
            fb = self._send_fallback(contents, in_run=in_run)
            if fb is not None:
                return fb
            raise AiLimitError("No AI provider configured.")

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
                return client.models.generate_content(model=model or config.GEMINI_MODEL or DEFAULT_MODEL, contents=contents)

            try:
                return ((interruptible(ask) if in_run else ask()).text or "").strip()
            except Exception as exc:
                if is_ai_limit_error(exc):
                    seconds = wait_for_limit(exc, limited)
                    if seconds is None:
                        logger.warning("Gemini limit reached: %s", str(exc)[:300])
                        try:
                            fb = self._send_fallback(contents, in_run=in_run)
                        except Exception as fb_exc:
                            logger.warning("Backup AI fallback also failed: %s", str(fb_exc)[:200])
                            raise AiLimitError(AI_LIMIT_MESSAGE) from exc
                        if fb is not None:
                            return fb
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
