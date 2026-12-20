"""Base contracts, normalized models, and deduplication helpers for job portals."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable, Literal, Protocol
from urllib.parse import urlsplit

import config

if TYPE_CHECKING:
    from playwright.sync_api import Page

    from core.questionnaire import QuestionnaireSolver

DEFAULT_PORTAL_ID = "naukri"

_LEGAL_SUFFIXES = re.compile(
    r"\b(?:pvt|private|ltd|limited|inc|incorporated|llc|llp|corp|corporation|co|company|india)\b\.?",
    re.IGNORECASE,
)
_TITLE_PARENS = re.compile(r"\([^)]*\)")
_TITLE_EXP_TAIL = re.compile(r"\b\d+\s*(?:[-–]|to)\s*\d+\s*(?:yrs?|years?)\b", re.IGNORECASE)
_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_LOCATION_OR_MODE_TAIL = re.compile(
    r"^(?:remote|hybrid|onsite|on[- ]site|wfh|work from home|pan india|india|"
    r"hyderabad|hyd|bengaluru|bangalore|blr|mumbai|bombay|pune|chennai|kolkata|delhi|new delhi|noida|gurugram|gurgaon|ncr)$",
    re.IGNORECASE,
)


def host_matches(url: str, allowed_hosts: tuple[str, ...]) -> bool:
    """Return True when the URL's host matches any allowed domain or its subdomains."""
    host = (urlsplit(url or "").hostname or "").lower()
    if not host:
        return False
    return any(host == domain or host.endswith(f".{domain}") for domain in allowed_hosts)


def make_job_id(platform: str, external_job_id: str) -> str:
    """Build a collision-free job key while keeping legacy Naukri numeric IDs compatible."""
    raw = str(external_job_id or "").strip()
    portal = (platform or DEFAULT_PORTAL_ID).strip().lower()
    if not raw:
        return ""
    if portal == DEFAULT_PORTAL_ID:
        return raw.removeprefix(f"{DEFAULT_PORTAL_ID}:")
    prefix = f"{portal}:"
    return raw if raw.startswith(prefix) else f"{prefix}{raw}"


def make_dedupe_key(company: str, title: str) -> str:
    """Return a canonical 'company::title' key for cross-portal duplicate detection."""
    comp = _LEGAL_SUFFIXES.sub(" ", (company or "").lower())
    comp_norm = _NON_ALNUM.sub(" ", comp).strip()
    role = _TITLE_PARENS.sub(" ", (title or "").lower())
    role = _TITLE_EXP_TAIL.sub(" ", role)
    # Strip trailing city/mode tags after a dash or pipe, e.g. 'React Dev - Hyderabad'
    # without stripping role qualifiers like '- Frontend' vs '- Backend' or '- I' vs '- II'.
    parts = re.split(r"\s+[-–|]\s+", role, maxsplit=1)
    if len(parts) == 2 and _LOCATION_OR_MODE_TAIL.match(parts[1].strip()):
        role = parts[0]
    role_norm = _NON_ALNUM.sub(" ", role).strip()
    if not comp_norm or not role_norm or comp_norm == "unknown":
        return ""
    return f"{comp_norm}::{role_norm}"


EXTERNAL_APPLY_PHRASES = (
    "apply on company site",
    "company site",
    "apply on employer site",
)


def is_external_apply_label(button_text: str) -> bool:
    """Return True if a button label indicates an external company-site application."""
    normalized = re.sub(r"\s+", " ", (button_text or "").strip().lower())
    return any(phrase in normalized for phrase in EXTERNAL_APPLY_PHRASES)


def parse_posted_age_hours(text: str) -> float | None:
    """Return the oldest a job can be, in hours, given a portal's posted label (None if unreadable).

    Whole-day labels round down on job sites, so '1 Day Ago' can mean anything up to 48 hours.
    Labels for the current day carry no exact hour and count as fresh.
    """
    low = (text or "").strip().lower()
    if re.search(r"just now|today|few (sec|min|hour|hr)", low):
        return 0.0
    if "yesterday" in low:
        return 48.0
    m = re.search(r"(\d+)\s*\+?\s*(sec|min|hr|hour|day|week|month)", low)
    if not m:
        return None
    value, unit = float(m.group(1)), m.group(2)
    if unit == "sec":
        return value / 3600.0
    if unit == "min":
        return value / 60.0
    if unit in ("hr", "hour"):
        return value
    return (value + 1) * {"day": 24.0, "week": 168.0, "month": 720.0}[unit]


_GENERIC_QUERY_TOKENS = frozenset(
    {
        "a",
        "an",
        "and",
        "architect",
        "associate",
        "consultant",
        "dev",
        "developer",
        "engineer",
        "engineering",
        "executive",
        "experience",
        "for",
        "fresher",
        "full",
        "hybrid",
        "ii",
        "iii",
        "in",
        "india",
        "intern",
        "iv",
        "job",
        "jobs",
        "jr",
        "junior",
        "lead",
        "manager",
        "of",
        "onsite",
        "opening",
        "openings",
        "part",
        "principal",
        "remote",
        "role",
        "senior",
        "software",
        "specialist",
        "sr",
        "staff",
        "the",
        "time",
        "work",
    }
)

_CITY_ALIASES: dict[str, tuple[str, ...]] = {
    "bengaluru": ("bengaluru", "bangalore", "blr"),
    "bangalore": ("bengaluru", "bangalore", "blr"),
    "mumbai": ("mumbai", "bombay", "navi mumbai", "thane"),
    "gurugram": ("gurugram", "gurgaon", "ncr"),
    "gurgaon": ("gurugram", "gurgaon", "ncr"),
    "delhi": ("delhi", "new delhi", "ncr", "noida", "gurugram", "gurgaon"),
    "ncr": ("ncr", "delhi", "new delhi", "noida", "gurugram", "gurgaon"),
    "noida": ("noida", "greater noida", "ncr"),
    "hyderabad": ("hyderabad", "secunderabad", "hyd"),
    "chennai": ("chennai", "madras"),
    "kolkata": ("kolkata", "calcutta"),
    "pune": ("pune",),
    "remote": ("remote", "work from home", "wfh", "anywhere"),
    "work from home": ("remote", "work from home", "wfh", "anywhere"),
    "wfh": ("remote", "work from home", "wfh", "anywhere"),
}


def _tokenize_query(text: str) -> list[str]:
    return re.findall(r"[a-z0-9+#]+(?:\.js)?|\.net", (text or "").lower())


def _contains_term(term: str, text: str) -> bool:
    if not term or not text:
        return False
    return bool(re.search(r"(?<!\w)" + re.escape(term) + r"(?!\w)", text))


def matches_location_filter(job_location: str, target_locations: tuple[str, ...]) -> bool:
    """Return True when a curated feed card's location matches the configured cities."""
    targets = [loc.strip().lower() for loc in target_locations if loc.strip()]
    if not targets:
        return True
    loc_text = re.sub(r"\s+", " ", (job_location or "").strip().lower())
    if not loc_text or "pan india" in loc_text or "anywhere" in loc_text:
        return True
    for target in targets:
        aliases = _CITY_ALIASES.get(target, (target,))
        if any(_contains_term(alias, loc_text) for alias in aliases):
            return True
    return False


_QA_TITLE_RE = re.compile(
    r"\b(?:tester|testing|qa|q\.a\.|sdet|quality assurance|quality analyst|test engineer|automation test(?:ing|er)?|manual test(?:ing|er)?)\b",
    re.IGNORECASE,
)
_QA_QUERY_RE = re.compile(
    r"\b(?:qa|q\.a\.|test|tester|testing|sdet|quality assurance|quality analyst)\b",
    re.IGNORECASE,
)
_TECH_TITLE_ALIASES: dict[str, tuple[str, ...]] = {
    "react": ("react", "reactjs", "react.js"),
    "reactjs": ("react", "reactjs", "react.js"),
    "react.js": ("react", "reactjs", "react.js"),
    "frontend": ("frontend", "ui"),
    "ui": ("ui", "frontend"),
    "node": ("node", "nodejs", "node.js"),
    "nodejs": ("node", "nodejs", "node.js"),
    "node.js": ("node", "nodejs", "node.js"),
    "next": ("next", "nextjs", "next.js"),
    "nextjs": ("next", "nextjs", "next.js"),
    "next.js": ("next", "nextjs", "next.js"),
    "vue": ("vue", "vuejs", "vue.js"),
    "vuejs": ("vue", "vuejs", "vue.js"),
    "vue.js": ("vue", "vuejs", "vue.js"),
    "angular": ("angular", "angularjs", "angular.js"),
    "angularjs": ("angular", "angularjs", "angular.js"),
    "angular.js": ("angular", "angularjs", "angular.js"),
    "javascript": ("javascript", "js"),
    "js": ("js", "javascript"),
    "typescript": ("typescript", "ts"),
    "ts": ("ts", "typescript"),
    "golang": ("golang", "go"),
    "go": ("go", "golang"),
    "postgres": ("postgres", "postgresql"),
    "postgresql": ("postgresql", "postgres"),
    "dotnet": ("dotnet", ".net"),
    ".net": (".net", "dotnet"),
}


def _normalize_role_text(text: str) -> str:
    norm = re.sub(r"\s+", " ", (text or "").lower()).strip()
    norm = re.sub(r"\bfront[\s\-]+end\b", "frontend", norm)
    norm = re.sub(r"\bback[\s\-]+end\b", "backend", norm)
    norm = re.sub(r"\bfull[\s\-]+stack\b", "fullstack", norm)
    return norm


def _token_matches(token: str, text_tokens: set[str]) -> bool:
    if token in text_tokens:
        return True
    aliases = _TECH_TITLE_ALIASES.get(token)
    return bool(aliases and any(alias in text_tokens for alias in aliases))


def _first_matching_query(text_norm: str, active_queries: list[str]) -> str | None:
    """Return the first query whose normalized phrase or distinctive tokens match `text_norm`."""
    tokens = set(_tokenize_query(text_norm))
    for query in active_queries:
        q_norm = _normalize_role_text(query)
        if q_norm and _contains_term(q_norm, text_norm):
            return query

        all_tokens = _tokenize_query(q_norm)
        is_fullstack = "fullstack" in all_tokens
        distinctive = [
            tok for tok in all_tokens
            if tok not in _GENERIC_QUERY_TOKENS and tok not in ("stack", "fullstack") and len(tok) >= 2
        ]
        if is_fullstack:
            if "fullstack" in tokens and (
                not distinctive or all(_token_matches(tok, tokens) for tok in distinctive)
            ):
                return query
            continue

        if distinctive:
            if all(_token_matches(tok, tokens) for tok in distinctive):
                return query
        elif all_tokens and all(_token_matches(tok, tokens) for tok in all_tokens):
            return query
    return None


def check_title_relevance(title: str, queries: tuple[str, ...]) -> str | None:
    """Return a skip reason if a job title is unrelated to configured queries, else None."""
    active_queries = [q.strip() for q in queries if q.strip()]
    if not active_queries:
        return None

    title_norm = _normalize_role_text(title)
    if not title_norm:
        return "Title did not match your keywords"

    wants_qa = any(_QA_QUERY_RE.search(q) for q in active_queries)
    if not wants_qa and _QA_TITLE_RE.search(title_norm):
        return "Skipped testing/QA role"

    if _first_matching_query(title_norm, active_queries) is not None:
        return None
    return f"Title did not match keywords: {title[:60]}"


def matches_query_filter(
    title: str,
    skills: tuple[str, ...],
    summary: str,
    queries: tuple[str, ...],
    *,
    default_label: str = "Curated feed",
) -> str | None:
    """Return the first configured keyword matching a curated feed card, or None if unrelated."""
    active_queries = [q.strip() for q in queries if q.strip()]
    if not active_queries:
        return default_label

    if not any(_QA_QUERY_RE.search(q) for q in active_queries) and _QA_TITLE_RE.search(title or ""):
        return None

    combined = " ".join([title or "", " ".join(skills), summary or ""]).lower()
    return _first_matching_query(_normalize_role_text(combined), active_queries)


@dataclass(frozen=True)
class PortalCapabilities:
    """Static metadata describing what a job portal supports and how it authenticates."""

    id: str
    display_name: str
    login_url: str
    allowed_hosts: tuple[str, ...]
    discovery_mode: Literal["search", "feed", "hybrid"] = "search"
    login_mode: Literal["playwright", "plain_browser"] = "playwright"
    supports_profile_refresh: bool = False
    default_daily_cap: int = 25
    default_delay_range: tuple[float, float] = (15.0, 30.0)
    implemented: bool = True


@dataclass(frozen=True)
class SearchConfig:
    """Snapshot of search parameters passed into portal job collection."""

    queries: tuple[str, ...]
    locations: tuple[str, ...]
    experience_years: int
    freshness_value: int
    freshness_unit: Literal["hours", "days"]
    freshness_days: int
    max_pages_per_query: int

    @classmethod
    def from_config(cls) -> "SearchConfig":
        unit: Literal["hours", "days"] = "hours" if config.FRESHNESS_UNIT == "hours" else "days"
        return cls(
            queries=tuple(config.SEARCH_QUERIES),
            locations=tuple(config.TARGET_LOCATIONS),
            experience_years=int(config.EXPERIENCE_YEARS),
            freshness_value=int(config.FRESHNESS_VALUE),
            freshness_unit=unit,
            freshness_days=int(config.FRESHNESS_DAYS),
            max_pages_per_query=int(config.MAX_PAGES_PER_QUERY),
        )


@dataclass(frozen=True)
class PortalConfig:
    """Per-portal execution limits and pacing for one run."""

    daily_cap: int
    min_delay_seconds: float
    max_delay_seconds: float
    enable_profile_refresh: bool


@dataclass(frozen=True)
class JobListing:
    """Metadata for a scraped job listing from any portal."""

    job_id: str
    title: str
    company: str
    location: str
    experience: str
    url: str
    query: str
    skills: tuple[str, ...] = ()
    summary: str = ""
    platform: str = DEFAULT_PORTAL_ID
    external_job_id: str = ""

    def __post_init__(self) -> None:
        portal = (self.platform or DEFAULT_PORTAL_ID).strip().lower()
        object.__setattr__(self, "platform", portal)
        prefix = f"{portal}:"
        raw = self.external_job_id.strip() if self.external_job_id else self.job_id.removeprefix(prefix)
        object.__setattr__(self, "external_job_id", raw)
        if portal != DEFAULT_PORTAL_ID and self.job_id and not self.job_id.startswith(prefix):
            object.__setattr__(self, "job_id", f"{prefix}{raw}")


@dataclass(frozen=True)
class ApplyOutcome:
    """Result of checking or attempting to apply to a single job."""

    status: str  # "applied", "dry_run", "skipped_external", "skipped_low_match", "skipped_unknown_question",
    # "skipped_cross_portal_duplicate", "already_applied_on_site", "unconfirmed", "blocked", "failed",
    # "ai_limit", "ready" (from check_job)
    reason: str = ""
    match_score: int | None = None
    description: str = ""  # key skills and job description, kept for interview preparation


class JobPortal(Protocol):
    """Contract implemented by each job portal adapter (Naukri, Foundit, Instahyre, Cutshort, Indeed)."""

    capabilities: PortalCapabilities

    def is_portal_url(self, url: str) -> bool: ...
    def is_login_url(self, url: str) -> bool: ...
    def is_access_denied(self, page: Page, status: int | None = None) -> bool: ...
    def verify_session(self, page: Page) -> bool: ...
    def refresh_profile(self, page: Page, *, dry_run: bool = False) -> bool: ...

    def collect_jobs(
        self,
        page: Page,
        search_cfg: SearchConfig,
        *,
        should_stop: Callable[[], bool] = lambda: False,
    ) -> list[JobListing]: ...

    def check_job(self, page: Page, job: JobListing) -> ApplyOutcome: ...

    def apply_to_job(
        self,
        page: Page,
        job: JobListing,
        solver: QuestionnaireSolver,
        *,
        dry_run: bool = False,
        match_score: int | None = None,
        on_submit: Callable[[], None] = lambda: None,
    ) -> ApplyOutcome: ...
