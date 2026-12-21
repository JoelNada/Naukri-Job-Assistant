"""Central configuration for the Naukri Auto-Apply background service."""

from __future__ import annotations

import json
import logging
import math
import os
import re
import sys
from pathlib import Path
from typing import Any
from dotenv import load_dotenv

from core.file_access import retry_if_busy
from core.secret_store import SECRET_KEYS, get_secret, set_secret

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
if os.getenv("NAUKRI_DATA_DIR"):
    APP_DATA_DIR = Path(os.environ["NAUKRI_DATA_DIR"])
elif getattr(sys, "frozen", False):
    _local_appdata = os.getenv("LOCALAPPDATA", "")
    APP_DATA_DIR = Path(_local_appdata) / "NaukriJobAssistant" if _local_appdata else Path.home() / ".naukri_job_assistant"
else:
    APP_DATA_DIR = BASE_DIR

load_dotenv(APP_DATA_DIR / ".env")
load_dotenv(BASE_DIR / ".env")

DATA_DIR = APP_DATA_DIR / "data"
# Dedicated browser profile for Naukri, separate from your personal Chrome profile.
BROWSER_PROFILE_DIR = DATA_DIR / "browser_profile"
# Older versions wrote login cookies here in plain text. Nothing reads it; it is deleted on start.
LEGACY_SESSION_FILE = DATA_DIR / "session.json"
APPLIED_JOBS_FILE = DATA_DIR / "applied_jobs.json"
USER_CONFIG_FILE = DATA_DIR / "user_config.json"
RESUME_PATH = APP_DATA_DIR / "resume.pdf"
LOGS_DIR = APP_DATA_DIR / "logs"

# Naukri URLs
NAUKRI_LOGIN_URL = "https://www.naukri.com/nlogin/login"
NAUKRI_PROFILE_URL = "https://www.naukri.com/mnjuser/profile"

# Search configuration (adjust to your target roles & cities)
SEARCH_QUERIES: list[str] = [
    "React Developer",
    "Java Full Stack Developer",
    "Spring Boot Developer",
    "Full Stack Developer",
    "Frontend Developer",
]
# Add more locations such as "Bengaluru", "Pune", "Remote" as needed.
TARGET_LOCATIONS: list[str] = ["Hyderabad"]
EXPERIENCE_YEARS: int = 4
# Applying within 48 hours of posting is the core use case, so it is the default.
FRESHNESS_DAYS: int = 2
FRESHNESS_UNIT: str = "hours"  # "days" or "hours"
FRESHNESS_VALUE: int = 48
MAX_PAGES_PER_QUERY: int = 3
RESUME_MATCH_FILTER_ENABLED: bool = False
RESUME_MATCH_THRESHOLD: int = 65

# Rate limits & anti-ban delays
DAILY_CAP: int = 35
MIN_DELAY_SECONDS: float = 15.0
MAX_DELAY_SECONDS: float = 30.0
ACTION_MIN_DELAY: float = 2.0
ACTION_MAX_DELAY: float = 5.0

# Execution modes. Dry run is the default: live applications are always an explicit choice.
DRY_RUN: bool = True
HEADLESS: bool = True
ENABLE_PROFILE_REFRESH: bool = True
FUZZY_MATCH_THRESHOLD: int = 78

# Browser preferences
LOCAL_BROWSER_PATH: str = os.getenv("LOCAL_BROWSER_PATH", "").strip()
# Optional corporate/office proxy (e.g. http://proxy.company.com:8080).
# Auto-detected from HTTPS_PROXY / HTTP_PROXY env vars if not set here.
HTTP_PROXY: str = os.getenv("HTTP_PROXY_OVERRIDE", "").strip()
# Optional Gemini API fallback for unknown questionnaire prompts
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL_OPTIONS: list[str] = [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
]
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()
# Optional backup / alternative OpenAI-compatible AI provider (Groq, OpenRouter, OpenAI, local Ollama)
AI_FALLBACK_PROVIDERS: dict[str, dict[str, Any]] = {
    "none": {"label": "None (Gemini only)", "base_url": "", "default_model": "", "needs_key": False},
    "groq": {
        "label": "Groq",
        "base_url": "https://api.groq.com/openai/v1",
        "default_model": "llama-3.3-70b-versatile",
        "needs_key": True,
    },
    "openrouter": {
        "label": "OpenRouter",
        "base_url": "https://openrouter.ai/api/v1",
        "default_model": "meta-llama/llama-3.3-70b-instruct:free",
        "needs_key": True,
    },
    "openai": {
        "label": "OpenAI",
        "base_url": "https://api.openai.com/v1",
        "default_model": "gpt-4o-mini",
        "needs_key": True,
    },
    "ollama": {
        "label": "Ollama (local, free, no key)",
        "base_url": "http://localhost:11434/v1",
        "default_model": "llama3.2",
        "needs_key": False,
    },
    "custom": {"label": "Custom OpenAI-compatible", "base_url": "", "default_model": "", "needs_key": True},
}
AI_FALLBACK_PROVIDER: str = os.getenv("AI_FALLBACK_PROVIDER", "none").strip().lower()
AI_FALLBACK_API_KEY: str = os.getenv("AI_FALLBACK_API_KEY", "").strip()
AI_FALLBACK_MODEL: str = os.getenv("AI_FALLBACK_MODEL", "").strip()
AI_FALLBACK_BASE_URL: str = os.getenv("AI_FALLBACK_BASE_URL", "").strip()
RESUME_MATCH_LOCAL_ONLY: bool = False

# Email summaries go out through the user's own Gmail, connected in Settings (see core/gmail.py).
# The Google sign-in client is the app creator's, made once in Google Cloud as a "Desktop app" client.
GOOGLE_OAUTH_CLIENT_ID: str = os.getenv("GOOGLE_OAUTH_CLIENT_ID", "").strip()
GOOGLE_OAUTH_CLIENT_SECRET: str = os.getenv("GOOGLE_OAUTH_CLIENT_SECRET", "").strip()
GMAIL_ADDRESS: str = ""
GMAIL_NAME: str = ""
EMAIL_SUMMARY_ENABLED: bool = True
NOTIFY_EMAIL_TO: str = ""

# Optional Telegram notification settings
TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "").strip()


# Multi-portal configuration (defaults to Naukri only for seamless upgrades)
ENABLED_PORTALS: list[str] = ["naukri"]
PORTAL_SETTINGS: dict[str, dict[str, Any]] = {}
CROSS_PORTAL_DEDUPE_DAYS: int = 30
EXCLUDED_COMPANIES: list[str] = []
EXCLUDED_TITLE_WORDS: list[str] = []
SAVED_ANSWERS_FILE: Path = DATA_DIR / "saved_answers.json"

# True when user_config.json existed but could not be read, so the GUI can tell the user.
SETTINGS_LOAD_FAILED: bool = False

# Candidate profile used as context for Gemini AI questionnaire answering
CANDIDATE_PROFILE: dict[str, str] = {
    "full_name": "",
    "current_company": "",
    "current_title": "",
    "total_experience": "",
    "current_ctc": "",
    "expected_ctc": "",
    "notice_period": "",
    "current_location": "",
    "preferred_locations": "",
    "willing_to_relocate": "",
    "work_authorization": "",
    "linkedin_url": "",
    "github_url": "",
    "skills": "",
    "additional_notes": "",
}


def get_portal_limits(
    portal_id: str,
    *,
    default_cap: int | None = None,
    default_delay: tuple[float, float] | None = None,
    supports_refresh: bool = True,
    default_refresh: bool | None = None,
) -> dict[str, Any]:
    """Return effective daily cap, delay range, and refresh flag for one portal."""
    pid = (portal_id or "naukri").strip().lower()
    override = PORTAL_SETTINGS.get(pid) or {}
    cap_default = DAILY_CAP if pid == "naukri" else (default_cap if default_cap is not None else DAILY_CAP)
    delay_default = (MIN_DELAY_SECONDS, MAX_DELAY_SECONDS) if pid == "naukri" else (default_delay or (MIN_DELAY_SECONDS, MAX_DELAY_SECONDS))
    cap = int(override["daily_cap"]) if "daily_cap" in override else int(cap_default)
    min_d = float(override["min_delay_seconds"]) if "min_delay_seconds" in override else float(delay_default[0])
    max_d = float(override["max_delay_seconds"]) if "max_delay_seconds" in override else float(delay_default[1])
    if MIN_DELAY_SECONDS == 0.0 and MAX_DELAY_SECONDS == 0.0 and "min_delay_seconds" not in override:
        min_d = max_d = 0.0
    refresh_base = ENABLE_PROFILE_REFRESH if default_refresh is None else default_refresh
    refresh = bool(override.get("enable_profile_refresh", refresh_base)) if supports_refresh else False
    return {
        "daily_cap": max(1, cap),
        "min_delay_seconds": max(0.0, min_d),
        "max_delay_seconds": max(min_d, max_d),
        "enable_profile_refresh": refresh,
    }


def ensure_runtime_dirs() -> None:
    """Create runtime data, browser profile, and log directories if missing."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    try:
        LEGACY_SESSION_FILE.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("Could not delete old cookie file %s: %s", LEGACY_SESSION_FILE, exc)


def get_default_user_config() -> dict[str, Any]:
    """Return a clean default user configuration dictionary (no personal data)."""
    return {
        "enabled_portals": list(ENABLED_PORTALS),
        "portal_settings": {k: dict(v) for k, v in PORTAL_SETTINGS.items()},
        "cross_portal_dedupe_days": int(CROSS_PORTAL_DEDUPE_DAYS),
        "excluded_companies": list(EXCLUDED_COMPANIES),
        "excluded_title_words": list(EXCLUDED_TITLE_WORDS),
        "search_queries": list(SEARCH_QUERIES),
        "target_locations": list(TARGET_LOCATIONS),
        "experience_years": int(EXPERIENCE_YEARS),
        "freshness_days": int(FRESHNESS_DAYS),
        "freshness_unit": FRESHNESS_UNIT,
        "freshness_value": int(FRESHNESS_VALUE),
        "max_pages_per_query": int(MAX_PAGES_PER_QUERY),
        "daily_cap": int(DAILY_CAP),
        "min_delay_seconds": float(MIN_DELAY_SECONDS),
        "max_delay_seconds": float(MAX_DELAY_SECONDS),
        "dry_run": bool(DRY_RUN),
        "headless": False,
        "enable_profile_refresh": bool(ENABLE_PROFILE_REFRESH),
        "schedule_enabled": False,
        "schedule_time": "10:00",
        "schedule_live": False,  # live applying on a schedule is always the user's own choice
        "local_browser_path": LOCAL_BROWSER_PATH,
        "resume_path": str(RESUME_PATH) if RESUME_PATH.exists() else "",
        "resume_match_filter_enabled": bool(RESUME_MATCH_FILTER_ENABLED),
        "resume_match_local_only": bool(RESUME_MATCH_LOCAL_ONLY),
        "resume_match_threshold": int(RESUME_MATCH_THRESHOLD),
        "gemini_api_key": GEMINI_API_KEY,
        "gemini_model": GEMINI_MODEL or "gemini-3.8-flash",
        "ai_fallback_provider": AI_FALLBACK_PROVIDER or "none",
        "ai_fallback_api_key": AI_FALLBACK_API_KEY,
        "ai_fallback_model": AI_FALLBACK_MODEL,
        "ai_fallback_base_url": AI_FALLBACK_BASE_URL,
        "gmail_address": "",
        "gmail_name": "",
        "email_summary_enabled": True,
        "notify_email_to": "",
        "welcome_sent_to": [],
        "sign_in_skipped": False,
        "candidate_profile": dict(CANDIDATE_PROFILE),
    }


def apply_user_config(cfg: dict[str, Any]) -> None:
    """Apply a user config dictionary to module-level config globals."""
    global ENABLED_PORTALS, PORTAL_SETTINGS, CROSS_PORTAL_DEDUPE_DAYS
    global EXCLUDED_COMPANIES, EXCLUDED_TITLE_WORDS
    global SEARCH_QUERIES, TARGET_LOCATIONS, EXPERIENCE_YEARS, FRESHNESS_DAYS
    global FRESHNESS_UNIT, FRESHNESS_VALUE
    global MAX_PAGES_PER_QUERY, DAILY_CAP, MIN_DELAY_SECONDS, MAX_DELAY_SECONDS
    global DRY_RUN, HEADLESS, ENABLE_PROFILE_REFRESH, LOCAL_BROWSER_PATH
    global RESUME_PATH, GEMINI_API_KEY, GEMINI_MODEL, CANDIDATE_PROFILE
    global AI_FALLBACK_PROVIDER, AI_FALLBACK_API_KEY, AI_FALLBACK_MODEL, AI_FALLBACK_BASE_URL
    global RESUME_MATCH_FILTER_ENABLED, RESUME_MATCH_LOCAL_ONLY, RESUME_MATCH_THRESHOLD
    global GMAIL_ADDRESS, GMAIL_NAME, EMAIL_SUMMARY_ENABLED, NOTIFY_EMAIL_TO

    if "enabled_portals" in cfg and isinstance(cfg["enabled_portals"], list):
        portals = list(dict.fromkeys(str(p).strip().lower() for p in cfg["enabled_portals"] if str(p).strip()))
        if portals:
            ENABLED_PORTALS = portals
    if "portal_settings" in cfg and isinstance(cfg["portal_settings"], dict):
        cleaned: dict[str, dict[str, Any]] = {}
        for pid, raw in cfg["portal_settings"].items():
            if not isinstance(raw, dict):
                continue
            entry: dict[str, Any] = {}
            if "daily_cap" in raw:
                entry["daily_cap"] = max(1, int(raw["daily_cap"]))
            if "min_delay_seconds" in raw:
                entry["min_delay_seconds"] = max(1.0, float(raw["min_delay_seconds"]))
            if "max_delay_seconds" in raw:
                low = float(entry.get("min_delay_seconds", MIN_DELAY_SECONDS))
                entry["max_delay_seconds"] = max(low, float(raw["max_delay_seconds"]))
            if "enable_profile_refresh" in raw:
                entry["enable_profile_refresh"] = bool(raw["enable_profile_refresh"])
            if entry:
                cleaned[str(pid).strip().lower()] = entry
        PORTAL_SETTINGS = cleaned
    if "cross_portal_dedupe_days" in cfg:
        CROSS_PORTAL_DEDUPE_DAYS = max(0, min(365, int(cfg["cross_portal_dedupe_days"])))
    if "excluded_companies" in cfg and isinstance(cfg["excluded_companies"], list):
        EXCLUDED_COMPANIES = [str(c).strip() for c in cfg["excluded_companies"] if str(c).strip()]
    if "excluded_title_words" in cfg and isinstance(cfg["excluded_title_words"], list):
        EXCLUDED_TITLE_WORDS = [str(w).strip() for w in cfg["excluded_title_words"] if str(w).strip()]
    if "search_queries" in cfg and isinstance(cfg["search_queries"], list):
        SEARCH_QUERIES = [str(q).strip() for q in cfg["search_queries"] if str(q).strip()]
    if "target_locations" in cfg and isinstance(cfg["target_locations"], list):
        TARGET_LOCATIONS = [str(loc).strip() for loc in cfg["target_locations"] if str(loc).strip()]
    if "experience_years" in cfg:
        EXPERIENCE_YEARS = max(0, int(cfg["experience_years"]))
    if "freshness_days" in cfg:
        FRESHNESS_DAYS = max(1, int(cfg["freshness_days"]))
    if "freshness_unit" in cfg:
        unit = str(cfg.get("freshness_unit") or FRESHNESS_UNIT).strip().lower()
        FRESHNESS_UNIT = unit if unit in ("days", "hours") else "days"
    if "freshness_value" in cfg:
        FRESHNESS_VALUE = max(1, int(cfg["freshness_value"]))
    elif "freshness_days" in cfg or "freshness_unit" in cfg:
        FRESHNESS_VALUE = FRESHNESS_DAYS if FRESHNESS_UNIT == "days" else FRESHNESS_DAYS * 24
    if "freshness_days" in cfg or "freshness_unit" in cfg or "freshness_value" in cfg:
        if FRESHNESS_UNIT == "days":
            FRESHNESS_DAYS = FRESHNESS_VALUE
        else:
            FRESHNESS_DAYS = max(1, math.ceil(FRESHNESS_VALUE / 24))
    if "max_pages_per_query" in cfg:
        MAX_PAGES_PER_QUERY = max(1, int(cfg["max_pages_per_query"]))
    if "daily_cap" in cfg:
        DAILY_CAP = max(1, int(cfg["daily_cap"]))
    if "min_delay_seconds" in cfg:
        MIN_DELAY_SECONDS = max(1.0, float(cfg["min_delay_seconds"]))
    if "max_delay_seconds" in cfg:
        MAX_DELAY_SECONDS = max(MIN_DELAY_SECONDS, float(cfg["max_delay_seconds"]))
    if "dry_run" in cfg:
        DRY_RUN = bool(cfg["dry_run"])
    if "headless" in cfg:
        HEADLESS = bool(cfg["headless"])
    if "enable_profile_refresh" in cfg:
        ENABLE_PROFILE_REFRESH = bool(cfg["enable_profile_refresh"])
    if "local_browser_path" in cfg:
        LOCAL_BROWSER_PATH = str(cfg["local_browser_path"] or "").strip()
    if "resume_path" in cfg and str(cfg["resume_path"] or "").strip():
        RESUME_PATH = Path(str(cfg["resume_path"]).strip())
    if "resume_match_filter_enabled" in cfg:
        RESUME_MATCH_FILTER_ENABLED = bool(cfg["resume_match_filter_enabled"])
    if "resume_match_local_only" in cfg:
        RESUME_MATCH_LOCAL_ONLY = bool(cfg["resume_match_local_only"])
    if "resume_match_threshold" in cfg:
        RESUME_MATCH_THRESHOLD = max(0, min(100, int(cfg["resume_match_threshold"])))
    if "gemini_api_key" in cfg:
        GEMINI_API_KEY = str(cfg["gemini_api_key"] or "").strip()
    if "gemini_model" in cfg and str(cfg["gemini_model"] or "").strip():
        chosen_model = str(cfg["gemini_model"]).strip()
        # Auto-migrate deprecated gemini-2.5-flash to gemini-3.8-flash
        if chosen_model == "gemini-2.5-flash":
            chosen_model = "gemini-3.8-flash"
        GEMINI_MODEL = chosen_model
    if "ai_fallback_provider" in cfg:
        prov = str(cfg["ai_fallback_provider"] or "none").strip().lower()
        AI_FALLBACK_PROVIDER = prov if prov in AI_FALLBACK_PROVIDERS else "none"
    if "ai_fallback_api_key" in cfg:
        AI_FALLBACK_API_KEY = str(cfg["ai_fallback_api_key"] or "").strip()
    if "ai_fallback_model" in cfg:
        AI_FALLBACK_MODEL = str(cfg["ai_fallback_model"] or "").strip()
    if "ai_fallback_base_url" in cfg:
        AI_FALLBACK_BASE_URL = str(cfg["ai_fallback_base_url"] or "").strip()
    if "gmail_address" in cfg:
        GMAIL_ADDRESS = str(cfg["gmail_address"] or "").strip()
    if "gmail_name" in cfg:
        GMAIL_NAME = str(cfg["gmail_name"] or "").strip()
    if "email_summary_enabled" in cfg:
        EMAIL_SUMMARY_ENABLED = bool(cfg["email_summary_enabled"])
    if "notify_email_to" in cfg:
        NOTIFY_EMAIL_TO = str(cfg["notify_email_to"] or "").strip()
    if "candidate_profile" in cfg and isinstance(cfg["candidate_profile"], dict):
        merged = dict(CANDIDATE_PROFILE)
        for k, v in cfg["candidate_profile"].items():
            if k in merged:
                merged[k] = str(v or "").strip()
        CANDIDATE_PROFILE = merged


def _write_user_config_file(cfg: dict[str, Any]) -> None:
    """Atomically write settings to disk, never including secrets."""
    public = {k: v for k, v in cfg.items() if k not in SECRET_KEYS}
    tmp_path = USER_CONFIG_FILE.with_suffix(".tmp")
    with tmp_path.open("w", encoding="utf-8") as fh:
        json.dump(public, fh, indent=2, ensure_ascii=False)
        fh.flush()
        os.fsync(fh.fileno())
    retry_if_busy(lambda: os.replace(tmp_path, USER_CONFIG_FILE))


def _keep_corrupt_copy() -> None:
    """Keep an unreadable settings file for recovery, with any old plain-text secrets removed."""
    try:
        text = USER_CONFIG_FILE.read_text(encoding="utf-8", errors="replace")
        names = "|".join(SECRET_KEYS)
        text = re.sub(rf'("(?:{names})"\s*:\s*)"(?:\\.|[^"\\\n])*"?', r'\1""', text)
        USER_CONFIG_FILE.with_suffix(".corrupt").write_text(text, encoding="utf-8")
    except OSError as exc:
        logger.warning("Could not keep a copy of the unreadable settings file: %s", exc)


def _migrate_plaintext_secrets(stored: dict[str, Any]) -> None:
    """Move secrets saved by older versions out of user_config.json into the credential store."""
    found = [name for name in SECRET_KEYS if name in stored]
    if not found:
        return
    # Remove the plain-text copies only once every secret is safely stored elsewhere.
    if all(set_secret(name, str(stored[name]).strip()) for name in found if str(stored[name] or "").strip()):
        _write_user_config_file(stored)
        logger.info("Moved saved keys and passwords into the system credential store.")


LEGACY_SMTP_KEYS = ("smtp_host", "smtp_port", "smtp_user", "smtp_password")


def load_user_config() -> dict[str, Any]:
    """Load user_config.json if present, apply it to globals, and return the merged dict.

    An unreadable file is kept as a .corrupt copy and replaced by safe defaults (dry run on).
    """
    global SETTINGS_LOAD_FAILED
    SETTINGS_LOAD_FAILED = False
    cfg = get_default_user_config()
    if USER_CONFIG_FILE.exists():
        try:
            stored = json.loads(retry_if_busy(lambda: USER_CONFIG_FILE.read_text(encoding="utf-8")))
            if not isinstance(stored, dict):
                raise ValueError("settings file is not a JSON object")
            # Mail-server settings from before Gmail was built in are no longer used.
            merged = {**cfg, **{k: v for k, v in stored.items() if k not in LEGACY_SMTP_KEYS}}
            if "freshness_days" in stored and "freshness_value" not in stored:
                # Saved before hours were supported: keep the user's choice, not the new default.
                merged.update(freshness_unit="days", freshness_value=stored["freshness_days"])
            profile = stored.get("candidate_profile")
            merged["candidate_profile"] = {**cfg["candidate_profile"], **(profile if isinstance(profile, dict) else {})}
            apply_user_config(merged)
        except (OSError, ValueError, TypeError) as exc:
            logger.error("Settings could not be read (%s). Using safe defaults with dry run on.", exc)
            _keep_corrupt_copy()
            SETTINGS_LOAD_FAILED = True
            cfg["dry_run"] = True
        else:
            cfg = merged
            _migrate_plaintext_secrets(stored)

    for name in SECRET_KEYS:
        cfg[name] = get_secret(name) or str(cfg.get(name) or "")
    apply_user_config(cfg)
    return cfg


def save_user_config(cfg: dict[str, Any]) -> bool:
    """Persist settings, with secrets going to the credential store.

    Returns False if a secret could not be stored; it then works until the app closes.
    """
    ensure_runtime_dirs()
    current = {
        "gemini_api_key": GEMINI_API_KEY,
        "ai_fallback_api_key": AI_FALLBACK_API_KEY,
    }
    apply_user_config(cfg)
    stored_ok = True
    for name in SECRET_KEYS:
        value = str(cfg.get(name) or "").strip()
        # Never delete a stored secret just because it could not be read earlier (both blank).
        if name in cfg and (value or current[name]) and value != get_secret(name):
            stored_ok = set_secret(name, value) and stored_ok
    _write_user_config_file(cfg)
    return stored_ok


# Load persisted settings and secrets
load_user_config()
