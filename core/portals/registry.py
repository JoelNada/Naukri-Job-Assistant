"""Registry of implemented job portal adapters and planned portal catalog metadata."""

from __future__ import annotations

from typing import Any

from core.portals.base import DEFAULT_PORTAL_ID, JobPortal, PortalCapabilities
from core.portals.naukri import NaukriPortal

PLANNED_PORTALS: tuple[PortalCapabilities, ...] = (
    PortalCapabilities(
        id="foundit",
        display_name="Foundit",
        login_url="https://www.foundit.in/rio/login",
        allowed_hosts=("foundit.in",),
        discovery_mode="search",
        login_mode="plain_browser",
        supports_profile_refresh=True,
        default_daily_cap=25,
        default_delay_range=(15.0, 30.0),
        implemented=False,
    ),
    PortalCapabilities(
        id="instahyre",
        display_name="Instahyre",
        login_url="https://www.instahyre.com/login/",
        allowed_hosts=("instahyre.com",),
        discovery_mode="feed",
        login_mode="playwright",
        supports_profile_refresh=False,
        default_daily_cap=15,
        default_delay_range=(12.0, 25.0),
        implemented=False,
    ),
    PortalCapabilities(
        id="cutshort",
        display_name="Cutshort",
        login_url="https://cutshort.io/login",
        allowed_hosts=("cutshort.io",),
        discovery_mode="hybrid",
        login_mode="plain_browser",
        supports_profile_refresh=False,
        default_daily_cap=15,
        default_delay_range=(15.0, 30.0),
        implemented=False,
    ),
    PortalCapabilities(
        id="indeed",
        display_name="Indeed",
        login_url="https://secure.indeed.com/auth",
        allowed_hosts=("indeed.com", "in.indeed.com", "smartapply.indeed.com"),
        discovery_mode="search",
        login_mode="plain_browser",
        supports_profile_refresh=False,
        default_daily_cap=15,
        default_delay_range=(20.0, 40.0),
        implemented=False,
    ),
)

_REGISTRY: dict[str, JobPortal] = {}


def register_portal(portal: JobPortal) -> None:
    """Register an implemented JobPortal adapter by its ID."""
    _REGISTRY[portal.capabilities.id] = portal


def unregister_portal(portal_id: str) -> None:
    """Remove a portal adapter from the registry (mainly used by tests)."""
    _REGISTRY.pop(portal_id, None)


def get_portal(portal_id: str = DEFAULT_PORTAL_ID) -> JobPortal:
    """Return the registered portal adapter or raise KeyError."""
    key = (portal_id or DEFAULT_PORTAL_ID).strip().lower()
    if key not in _REGISTRY:
        raise KeyError(f"Portal '{key}' is not available yet.")
    return _REGISTRY[key]


def is_implemented_portal(portal_id: str) -> bool:
    return (portal_id or "").strip().lower() in _REGISTRY


def list_portals() -> list[JobPortal]:
    """Return all registered (implemented) portals in catalog order."""
    order = [DEFAULT_PORTAL_ID, *(cap.id for cap in PLANNED_PORTALS)]
    ordered = [_REGISTRY[pid] for pid in order if pid in _REGISTRY]
    extras = [portal for pid, portal in _REGISTRY.items() if pid not in order]
    return [*ordered, *extras]


def list_portal_catalog() -> list[dict[str, Any]]:
    """Return metadata for all known portals (implemented first, then planned) for the UI."""
    seen: set[str] = set()
    items: list[PortalCapabilities] = []
    for portal in list_portals():
        items.append(portal.capabilities)
        seen.add(portal.capabilities.id)
    for planned in PLANNED_PORTALS:
        if planned.id not in seen:
            items.append(planned)
    return [
        {
            "id": cap.id,
            "name": cap.display_name,
            "discoveryMode": cap.discovery_mode,
            "loginMode": cap.login_mode,
            "supportsRefresh": cap.supports_profile_refresh,
            "defaultCap": cap.default_daily_cap,
            "defaultDelay": list(cap.default_delay_range),
            "implemented": cap.implemented and cap.id in _REGISTRY,
        }
        for cap in items
    ]


def portal_display_name(portal_id: str) -> str:
    key = (portal_id or DEFAULT_PORTAL_ID).strip().lower()
    if key == "manual":
        return "Manual"
    if key in _REGISTRY:
        return _REGISTRY[key].capabilities.display_name
    for cap in PLANNED_PORTALS:
        if cap.id == key:
            return cap.display_name
    return key.capitalize()


# Register built-in Naukri adapter on import.
register_portal(NaukriPortal())
