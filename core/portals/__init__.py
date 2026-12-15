"""Job portal adapter interfaces and registry."""

from core.portals.base import (
    DEFAULT_PORTAL_ID,
    ApplyOutcome,
    JobListing,
    JobPortal,
    PortalCapabilities,
    PortalConfig,
    SearchConfig,
    host_matches,
    make_dedupe_key,
    make_job_id,
)
from core.portals.registry import (
    PLANNED_PORTALS,
    get_portal,
    is_implemented_portal,
    list_portal_catalog,
    list_portals,
    portal_display_name,
    register_portal,
    unregister_portal,
)

__all__ = [
    "ApplyOutcome",
    "DEFAULT_PORTAL_ID",
    "JobListing",
    "JobPortal",
    "PLANNED_PORTALS",
    "PortalCapabilities",
    "PortalConfig",
    "SearchConfig",
    "get_portal",
    "host_matches",
    "is_implemented_portal",
    "list_portal_catalog",
    "list_portals",
    "make_dedupe_key",
    "make_job_id",
    "portal_display_name",
    "register_portal",
    "unregister_portal",
]
