"""Central configuration for the Naukri Auto-Apply background service."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from typing import Any
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent
if getattr(sys, "frozen", False):
    _local_appdata = os.getenv("LOCALAPPDATA", "")
    APP_DATA_DIR = Path(_local_appdata) / "NaukriJobAssistant" if _local_appdata else Path.home() / ".naukri_job_assistant"
else:
    APP_DATA_DIR = BASE_DIR

load_dotenv(APP_DATA_DIR / ".env")
load_dotenv(BASE_DIR / ".env")

DATA_DIR = APP_DATA_DIR / "data"
# Dedicated isolated browser profile for Naukri automation (separate from your personal Chrome profile
# so Chrome can launch with --remote-debugging-port even when your personal Chrome is open).
BROWSER_PROFILE_DIR = DATA_DIR / "browser_profile"
SESSION_FILE = DATA_DIR / "session.json"
APPLIED_JOBS_FILE = DATA_DIR / "applied_jobs.json"
USER_CONFIG_FILE = DATA_DIR / "user_config.json"
RESUME_PATH = APP_DATA_DIR / "resume.pdf"
LOGS_DIR = APP_DATA_DIR / "logs"

# Naukri URLs
NAUKRI_HOME_URL = "https://www.naukri.com/"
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
FRESHNESS_DAYS: int = 7
FRESHNESS_UNIT: str = "days"  # "days" or "hours"
FRESHNESS_VALUE: int = 7
MAX_PAGES_PER_QUERY: int = 3
RESUME_MATCH_FILTER_ENABLED: bool = False
RESUME_MATCH_THRESHOLD: int = 65

# Rate limits & anti-ban delays
DAILY_CAP: int = 35
MIN_DELAY_SECONDS: float = 15.0
MAX_DELAY_SECONDS: float = 30.0
ACTION_MIN_DELAY: float = 2.0
ACTION_MAX_DELAY: float = 5.0

# Execution modes
DRY_RUN: bool = False
HEADLESS: bool = True
ENABLE_PROFILE_REFRESH: bool = True
FUZZY_MATCH_THRESHOLD: int = 78

# Browser preferences
# "local_cdp" spawns/attaches to your real local Chrome/Edge with CDP (avoids Playwright login blocks).
# "playwright" uses Playwright's launch_persistent_context directly.
BROWSER_MODE: str = os.getenv("BROWSER_MODE", "local_cdp").strip().lower()
CDP_PORT: int = int(os.getenv("CDP_PORT", "9222"))
LOCAL_BROWSER_PATH: str = os.getenv("LOCAL_BROWSER_PATH", "").strip()
BROWSER_CHANNEL: str = os.getenv("BROWSER_CHANNEL", "chrome").strip()
# Optional corporate/office proxy (e.g. http://proxy.company.com:8080).
# Auto-detected from HTTPS_PROXY / HTTP_PROXY env vars if not set here.
HTTP_PROXY: str = os.getenv("HTTP_PROXY_OVERRIDE", "").strip()
USER_AGENT: str = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/134.0.0.0 Safari/537.36"
)

# Optional Gemini API fallback for unknown questionnaire prompts
GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL_OPTIONS: list[str] = [
    "gemini-3.8-flash",
    "gemini-3.5-flash-lite",
    "gemini-4-hydrogen",
]
GEMINI_MODEL: str = os.getenv("GEMINI_MODEL", "gemini-3.8-flash").strip()

# Optional Email notification settings
SMTP_HOST: str = os.getenv("SMTP_HOST", "smtp.gmail.com").strip()
SMTP_PORT: int = int(os.getenv("SMTP_PORT", "587"))
SMTP_USER: str = os.getenv("SMTP_USER", "").strip()
SMTP_PASSWORD: str = os.getenv("SMTP_PASSWORD", "").strip()
NOTIFY_EMAIL_TO: str = os.getenv("NOTIFY_EMAIL_TO", "").strip()

# Optional Telegram notification settings
TELEGRAM_BOT_TOKEN: str = os.getenv("TELEGRAM_BOT_TOKEN", "").strip()
TELEGRAM_CHAT_ID: str = os.getenv("TELEGRAM_CHAT_ID", "").strip()


# Candidate profile used as context for Gemini AI questionnaire answering
CANDIDATE_PROFILE: dict[str, str] = {
    "full_name": "",
    "total_experience": "",
    "current_ctc": "",
    "expected_ctc": "",
    "notice_period": "",
    "current_location": "",
    "preferred_locations": "",
    "willing_to_relocate": "Yes",
    "skills": "",
    "additional_notes": "",
}


def ensure_runtime_dirs() -> None:
    """Create runtime data, browser profile, and log directories if missing."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    BROWSER_PROFILE_DIR.mkdir(parents=True, exist_ok=True)
    LOGS_DIR.mkdir(parents=True, exist_ok=True)


def get_default_user_config() -> dict[str, Any]:
    """Return a clean default user configuration dictionary (no personal data)."""
    return {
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
        "cdp_port": int(CDP_PORT),
        "local_browser_path": LOCAL_BROWSER_PATH,
        "resume_path": str(RESUME_PATH) if RESUME_PATH.exists() else "",
        "resume_match_filter_enabled": bool(RESUME_MATCH_FILTER_ENABLED),
        "resume_match_threshold": int(RESUME_MATCH_THRESHOLD),
        "gemini_api_key": GEMINI_API_KEY,
        "gemini_model": GEMINI_MODEL or "gemini-3.8-flash",
        "smtp_host": SMTP_HOST or "smtp.gmail.com",
        "smtp_port": int(SMTP_PORT or 587),
        "smtp_user": SMTP_USER,
        "smtp_password": SMTP_PASSWORD,
        "notify_email_to": NOTIFY_EMAIL_TO,
        "candidate_profile": dict(CANDIDATE_PROFILE),
    }


def apply_user_config(cfg: dict[str, Any]) -> None:
    """Apply a user config dictionary to module-level config globals."""
    global SEARCH_QUERIES, TARGET_LOCATIONS, EXPERIENCE_YEARS, FRESHNESS_DAYS
    global FRESHNESS_UNIT, FRESHNESS_VALUE
    global MAX_PAGES_PER_QUERY, DAILY_CAP, MIN_DELAY_SECONDS, MAX_DELAY_SECONDS
    global DRY_RUN, HEADLESS, ENABLE_PROFILE_REFRESH, CDP_PORT, LOCAL_BROWSER_PATH
    global RESUME_PATH, GEMINI_API_KEY, GEMINI_MODEL, CANDIDATE_PROFILE
    global RESUME_MATCH_FILTER_ENABLED, RESUME_MATCH_THRESHOLD
    global SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, NOTIFY_EMAIL_TO

    if "search_queries" in cfg and isinstance(cfg["search_queries"], list):
        SEARCH_QUERIES = [str(q).strip() for q in cfg["search_queries"] if str(q).strip()]
    if "target_locations" in cfg and isinstance(cfg["target_locations"], list):
        TARGET_LOCATIONS = [str(loc).strip() for loc in cfg["target_locations"] if str(loc).strip()]
    if "experience_years" in cfg:
        EXPERIENCE_YEARS = max(0, int(cfg["experience_years"]))
    if "freshness_days" in cfg:
        FRESHNESS_DAYS = max(1, int(cfg["freshness_days"]))
    unit = str(cfg.get("freshness_unit", "days")).strip().lower()
    FRESHNESS_UNIT = unit if unit in ("days", "hours") else "days"
    if "freshness_value" in cfg:
        FRESHNESS_VALUE = max(1, int(cfg["freshness_value"]))
    else:
        FRESHNESS_VALUE = FRESHNESS_DAYS
    if FRESHNESS_UNIT == "days":
        FRESHNESS_DAYS = FRESHNESS_VALUE
    else:
        import math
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
    if "cdp_port" in cfg:
        CDP_PORT = int(cfg["cdp_port"])
    if "local_browser_path" in cfg:
        LOCAL_BROWSER_PATH = str(cfg["local_browser_path"] or "").strip()
    if "resume_path" in cfg and str(cfg["resume_path"] or "").strip():
        RESUME_PATH = Path(str(cfg["resume_path"]).strip())
    if "resume_match_filter_enabled" in cfg:
        RESUME_MATCH_FILTER_ENABLED = bool(cfg["resume_match_filter_enabled"])
    if "resume_match_threshold" in cfg:
        RESUME_MATCH_THRESHOLD = max(0, min(100, int(cfg["resume_match_threshold"] or 65)))
    if "gemini_api_key" in cfg:
        GEMINI_API_KEY = str(cfg["gemini_api_key"] or "").strip()
    if "gemini_model" in cfg and str(cfg["gemini_model"] or "").strip():
        chosen_model = str(cfg["gemini_model"]).strip()
        # Auto-migrate deprecated gemini-2.5-flash to gemini-3.8-flash
        if chosen_model == "gemini-2.5-flash":
            chosen_model = "gemini-3.8-flash"
        GEMINI_MODEL = chosen_model
    if "smtp_host" in cfg and str(cfg["smtp_host"] or "").strip():
        SMTP_HOST = str(cfg["smtp_host"]).strip()
    if "smtp_port" in cfg:
        SMTP_PORT = int(cfg["smtp_port"] or 587)
    if "smtp_user" in cfg:
        SMTP_USER = str(cfg["smtp_user"] or "").strip()
    if "smtp_password" in cfg:
        SMTP_PASSWORD = str(cfg["smtp_password"] or "").strip()
    if "notify_email_to" in cfg:
        NOTIFY_EMAIL_TO = str(cfg["notify_email_to"] or "").strip()
    if "candidate_profile" in cfg and isinstance(cfg["candidate_profile"], dict):
        merged = dict(CANDIDATE_PROFILE)
        for k, v in cfg["candidate_profile"].items():
            if k in merged:
                merged[k] = str(v or "").strip()
        CANDIDATE_PROFILE = merged


def load_user_config() -> dict[str, Any]:
    """Load user_config.json if present, apply it to globals, and return the merged dict."""
    cfg = get_default_user_config()
    if USER_CONFIG_FILE.exists():
        try:
            stored = json.loads(USER_CONFIG_FILE.read_text(encoding="utf-8"))
            if isinstance(stored, dict):
                for k, v in stored.items():
                    if k == "candidate_profile" and isinstance(v, dict):
                        cfg["candidate_profile"].update(v)
                    else:
                        cfg[k] = v
        except Exception:
            pass
    apply_user_config(cfg)
    return cfg


def save_user_config(cfg: dict[str, Any]) -> None:
    """Persist user configuration to user_config.json and apply to globals."""
    ensure_runtime_dirs()
    apply_user_config(cfg)
    USER_CONFIG_FILE.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")


# Auto-load persisted GUI/user settings if present
if USER_CONFIG_FILE.exists():
    load_user_config()
