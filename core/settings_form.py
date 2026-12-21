"""Reads and saves the settings shown in the interface, without ever sending secrets to it."""

from __future__ import annotations

import re
from typing import Any

import config
from core import admins, gmail
from core.portals.registry import is_implemented_portal, list_portal_catalog
from core.schedule import is_time
from core.secret_store import SECRET_KEYS

NUMBERS: dict[str, tuple[str, int, int]] = {
    "experience_years": ("Experience", 0, 50),
    "freshness_value": ("Job freshness", 1, 720),
    "max_pages_per_query": ("Pages per keyword", 1, 20),
    "daily_cap": ("Daily limit", 1, 200),
    "resume_match_threshold": ("Minimum match", 0, 100),
    "cross_portal_dedupe_days": ("Cross-portal duplicate window", 0, 365),
}
SWITCHES = (
    "dry_run",
    "headless",
    "enable_profile_refresh",
    "resume_match_filter_enabled",
    "resume_match_local_only",
    "sidebar_expanded",
    "schedule_enabled",
    "schedule_live",
    "email_summary_enabled",
    "sign_in_skipped",
)
LISTS = ("search_queries", "target_locations", "excluded_companies", "excluded_title_words")
TEXTS = (
    "resume_path",
    "gemini_model",
    "ai_fallback_provider",
    "ai_fallback_model",
    "ai_fallback_base_url",
    "notify_email_to",
    "schedule_time",
)


class SettingsError(ValueError):
    """Some values are not valid. `fields` maps each one to a message for the user."""

    def __init__(self, fields: dict[str, str]) -> None:
        super().__init__(" ".join(fields.values()))
        self.fields = fields


def settings_view(cfg: dict[str, Any]) -> dict[str, Any]:
    view = {
        key: value
        for key, value in cfg.items()
        if key in {*NUMBERS, *SWITCHES, *LISTS, *TEXTS, "freshness_unit", "candidate_profile", "enabled_portals", "portal_settings"}
    }
    view["secrets_saved"] = {name: bool(cfg.get(name)) for name in SECRET_KEYS}
    view["model_options"] = list(config.GEMINI_MODEL_OPTIONS)
    view["ai_fallback_providers"] = [
        {"id": pid, **meta} for pid, meta in config.AI_FALLBACK_PROVIDERS.items()
    ]
    view["portal_catalog"] = list_portal_catalog()
    view.setdefault("enabled_portals", ["naukri"])
    view.setdefault("portal_settings", {})
    view.setdefault("cross_portal_dedupe_days", 30)
    view.setdefault("excluded_companies", [])
    view.setdefault("excluded_title_words", [])
    view.setdefault("resume_match_local_only", False)
    view.setdefault("ai_fallback_provider", "none")
    view.setdefault("ai_fallback_model", "")
    view.setdefault("ai_fallback_base_url", "")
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


def _is_whole_number(raw: Any, low: int, high: int) -> int | None:
    text = str(raw).strip()
    if not (text.isascii() and text.isdecimal()):
        return None
    val = int(text)
    return val if low <= val <= high else None


def merge_settings(cfg: dict[str, Any], changes: dict[str, Any]) -> dict[str, Any]:
    """Return `cfg` with validated changes. Unknown keys are ignored; nothing is guessed."""
    merged = {
        **cfg,
        "candidate_profile": dict(cfg.get("candidate_profile") or {}),
        "portal_settings": {k: dict(v) for k, v in (cfg.get("portal_settings") or {}).items() if isinstance(v, dict)},
    }
    errors: dict[str, str] = {}
    unit = changes.get("freshness_unit", merged.get("freshness_unit"))
    if unit not in ("days", "hours"):
        errors["freshness_unit"] = "Choose days or hours."
    merged["freshness_unit"] = unit

    for key, (label, low, high) in NUMBERS.items():
        if key == "freshness_value" and unit == "days":
            high = 30
        default_fallback = 30 if key == "cross_portal_dedupe_days" else ""
        val = _is_whole_number(changes.get(key, merged.get(key, default_fallback)), low, high)
        if val is None:
            errors[key] = f"{label} must be a whole number from {low} to {high}."
        else:
            merged[key] = val
    for key in SWITCHES:
        if key in changes:
            merged[key] = changes[key] is True
    for key in LISTS:
        if key in changes:
            raw_list = changes[key]
            if not isinstance(raw_list, list):
                errors[key] = f"Expected a list for {key.replace('_', ' ')}."
            else:
                merged[key] = list(dict.fromkeys(str(item).strip() for item in raw_list if str(item).strip()))
    if "enabled_portals" in changes:
        raw_portals = changes["enabled_portals"]
        if not isinstance(raw_portals, list):
            errors["enabled_portals"] = "Choose at least one job portal."
        else:
            chosen = list(dict.fromkeys(str(p).strip().lower() for p in raw_portals if str(p).strip()))
            invalid = [p for p in chosen if not is_implemented_portal(p)]
            if not chosen:
                errors["enabled_portals"] = "Keep at least one job portal enabled."
            elif invalid:
                errors["enabled_portals"] = f"Portal not available yet: {', '.join(invalid)}."
            else:
                merged["enabled_portals"] = chosen
    naukri_cap_from_portal = False
    if "portal_settings" in changes:
        if not isinstance(changes["portal_settings"], dict):
            errors["portal_settings"] = "Portal settings must be an object."
        else:
            known_ids = {item["id"] for item in list_portal_catalog()}
            for pid_raw, portal_changes in changes["portal_settings"].items():
                pid = str(pid_raw).strip().lower()
                if pid not in known_ids:
                    errors[f"portal_settings.{pid}"] = f"Unknown portal: {pid}."
                    continue
                if not isinstance(portal_changes, dict):
                    errors[f"portal_settings.{pid}"] = f"Settings for {pid} must be an object."
                    continue
                entry = dict(merged["portal_settings"].get(pid) or {})
                if "daily_cap" in portal_changes:
                    cap_val = _is_whole_number(portal_changes["daily_cap"], 1, 200)
                    if cap_val is None:
                        errors[f"portal_settings.{pid}.daily_cap"] = f"Daily limit for {pid} must be a whole number from 1 to 200."
                    else:
                        entry["daily_cap"] = cap_val
                        if pid == "naukri":
                            naukri_cap_from_portal = True
                if "min_delay_seconds" in portal_changes:
                    min_val = _is_whole_number(portal_changes["min_delay_seconds"], 1, 300)
                    if min_val is None:
                        errors[f"portal_settings.{pid}.min_delay_seconds"] = f"Minimum delay for {pid} must be 1 to 300 seconds."
                    else:
                        entry["min_delay_seconds"] = min_val
                if "max_delay_seconds" in portal_changes:
                    max_val = _is_whole_number(portal_changes["max_delay_seconds"], 1, 600)
                    if max_val is None:
                        errors[f"portal_settings.{pid}.max_delay_seconds"] = f"Maximum delay for {pid} must be 1 to 600 seconds."
                    else:
                        entry["max_delay_seconds"] = max_val
                if "min_delay_seconds" in entry and "max_delay_seconds" in entry and entry["max_delay_seconds"] < entry["min_delay_seconds"]:
                    errors[f"portal_settings.{pid}.max_delay_seconds"] = f"Maximum delay for {pid} must be at least the minimum delay."
                if "enable_profile_refresh" in portal_changes:
                    entry["enable_profile_refresh"] = portal_changes["enable_profile_refresh"] is True
                merged["portal_settings"][pid] = entry
    # Keep top-level daily_cap and portal_settings.naukri.daily_cap synchronized so either UI control wins cleanly.
    if naukri_cap_from_portal and "daily_cap" in merged["portal_settings"].get("naukri", {}):
        merged["daily_cap"] = merged["portal_settings"]["naukri"]["daily_cap"]
    elif "daily_cap" in changes and "daily_cap" in merged and "naukri" in merged["portal_settings"] and "daily_cap" in merged["portal_settings"]["naukri"]:
        merged["portal_settings"]["naukri"]["daily_cap"] = merged["daily_cap"]
    for key in (*TEXTS, *SECRET_KEYS):
        if key in changes:
            merged[key] = str(changes[key] or "").strip()
    provider = str(merged.get("ai_fallback_provider") or "none").strip().lower()
    if provider not in config.AI_FALLBACK_PROVIDERS:
        errors["ai_fallback_provider"] = "Choose a supported backup AI provider."
    else:
        merged["ai_fallback_provider"] = provider
    base_url = str(merged.get("ai_fallback_base_url") or "").strip()
    if base_url and provider != "none":
        from urllib.parse import urlsplit

        parsed = urlsplit(base_url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            errors["ai_fallback_base_url"] = "Enter a valid http:// or https:// base URL."
        elif parsed.scheme == "http" and parsed.hostname.lower() not in ("localhost", "127.0.0.1", "::1"):
            errors["ai_fallback_base_url"] = "Use https:// for remote backup AI providers."
    if "candidate_profile" in changes:
        raw_profile = changes["candidate_profile"]
        if not isinstance(raw_profile, dict):
            errors["candidate_profile"] = "Candidate profile must be an object."
        else:
            for key, value in raw_profile.items():
                if key in config.CANDIDATE_PROFILE:
                    merged["candidate_profile"][key] = str(value or "").strip()

    if not is_time(str(merged.get("schedule_time", "10:00"))):
        errors["schedule_time"] = "Enter the time as hours and minutes, for example 10:00."

    address = merged.get("notify_email_to") or ""
    if address and not re.fullmatch(r"[^@\s,;<>]+@[^@\s,;<>]+\.[^@\s,;<>]+", address):
        errors["notify_email_to"] = "Enter one email address, like name@gmail.com."
    if errors:
        raise SettingsError(errors)
    merged["freshness_days"] = merged["freshness_value"] if unit == "days" else (merged["freshness_value"] + 23) // 24
    return merged
