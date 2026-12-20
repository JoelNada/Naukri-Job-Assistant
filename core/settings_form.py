"""Reads and saves the settings shown in the interface, without ever sending secrets to it."""

from __future__ import annotations

import re
from typing import Any

import config
from core import admins, gmail
from core.secret_store import SECRET_KEYS

NUMBERS: dict[str, tuple[str, int, int]] = {
    "experience_years": ("Experience", 0, 50),
    "freshness_value": ("Job freshness", 1, 720),
    "max_pages_per_query": ("Pages per keyword", 1, 20),
    "daily_cap": ("Daily limit", 1, 200),
    "resume_match_threshold": ("Minimum match", 0, 100),
}
SWITCHES = ("dry_run", "headless", "enable_profile_refresh", "resume_match_filter_enabled", "sidebar_expanded", "email_summary_enabled", "sign_in_skipped")
LISTS = ("search_queries", "target_locations")
TEXTS = ("resume_path", "gemini_model", "notify_email_to")


class SettingsError(ValueError):
    """Some values are not valid. `fields` maps each one to a message for the user."""

    def __init__(self, fields: dict[str, str]) -> None:
        super().__init__(" ".join(fields.values()))
        self.fields = fields


def settings_view(cfg: dict[str, Any]) -> dict[str, Any]:
    view = {key: value for key, value in cfg.items() if key in {*NUMBERS, *SWITCHES, *LISTS, *TEXTS, "freshness_unit", "candidate_profile"}}
    view["secrets_saved"] = {name: bool(cfg.get(name)) for name in SECRET_KEYS}
    view["model_options"] = list(config.GEMINI_MODEL_OPTIONS)
    view["gmail"] = {
        "available": gmail.is_available(),
        "address": str(cfg.get("gmail_address") or ""),
        "name": str(cfg.get("gmail_name") or ""),
    }
    # Shows the Admin button. The dashboard's data is guarded again by Supabase.
    view["is_admin"] = admins.is_admin(view["gmail"]["address"])
    view.setdefault("sidebar_expanded", False)
    view.setdefault("sign_in_skipped", False)
    return view


def merge_settings(cfg: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """Return `cfg` with validated changes. Unknown keys are ignored; nothing is guessed."""
    merged = {**cfg, "candidate_profile": dict(cfg.get("candidate_profile") or {})}
    errors: dict[str, str] = {}
    unit = changes.get("freshness_unit", merged.get("freshness_unit"))
    if unit not in ("days", "hours"):
        errors["freshness_unit"] = "Choose days or hours."
    merged["freshness_unit"] = unit

    for key, (label, low, high) in NUMBERS.items():
        if key == "freshness_value" and unit == "days":
            high = 30
        text = str(changes.get(key, merged.get(key, ""))).strip()
        if not (text.isascii() and text.isdecimal()) or not low <= int(text) <= high:
            errors[key] = f"{label} must be a whole number from {low} to {high}."
        else:
            merged[key] = int(text)
    for key in SWITCHES:
        if key in changes:
            merged[key] = changes[key] is True
    for key in LISTS:
        if key in changes:
            merged[key] = list(dict.fromkeys(str(item).strip() for item in changes[key] if str(item).strip()))
    for key in (*TEXTS, *SECRET_KEYS):
        if key in changes:
            merged[key] = str(changes[key] or "").strip()
    for key, value in (changes.get("candidate_profile") or {}).items():
        if key in config.CANDIDATE_PROFILE:
            merged["candidate_profile"][key] = str(value or "").strip()

    address = merged.get("notify_email_to") or ""
    if address and not re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", address):
        errors["notify_email_to"] = "Enter one email address, like name@gmail.com."
    if errors:
        raise SettingsError(errors)
    merged["freshness_days"] = merged["freshness_value"] if unit == "days" else (merged["freshness_value"] + 23) // 24
    return merged
