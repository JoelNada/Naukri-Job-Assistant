"""Instahyre.com adapter implementing the JobPortal protocol for curated feed discovery."""

from __future__ import annotations

import logging
import re
from typing import Callable
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from core.ai import AiLimitError
from core.browser import SessionExpiredError, SiteBlockedError, human_delay
from core.form_filler import (
    DEFAULT_DISALLOWED_PROMPTS,
    close_container_safely,
    extract_question_from_container,
    fill_question_answer,
    safe_click,
)
from core.portals.base import (
    ApplyOutcome,
    JobListing,
    PortalCapabilities,
    SearchConfig,
    host_matches,
    is_external_apply_label,
    make_job_id,
    parse_posted_age_hours,
)
from core.questionnaire import QuestionnaireSolver
from core.resume_matcher import KEY_SKILLS_PREFIX
from core.stopping import RunStopped, check_stop

logger = logging.getLogger(__name__)

INSTAHYRE_LOGIN_URL = "https://www.instahyre.com/login/"
INSTAHYRE_OPPORTUNITIES_URL = "https://www.instahyre.com/candidate/opportunities/"

INSTAHYRE_CAPABILITIES = PortalCapabilities(
    id="instahyre",
    display_name="Instahyre",
    login_url=INSTAHYRE_LOGIN_URL,
    allowed_hosts=("instahyre.com",),
    discovery_mode="feed",
    login_mode="playwright",
    supports_profile_refresh=False,
    default_daily_cap=15,
    default_delay_range=(12.0, 25.0),
    implemented=True,
)

# Sections listing other jobs whose "Applied" badges do not belong to the active opportunity.
_OTHER_JOBS = (
    "aside *, [class*='similar' i] *, [class*='recommend' i] *, [class*='related' i] *, "
    "[class*='other-job' i] *, [class*='other-opportunit' i] *, [role='dialog'] *"
)
_CARD_SELECTOR = (
    "div.employer-block, div.opportunity-card, article.opportunity-card, "
    "div[data-opportunity-id], div[data-job-id], article[data-job-id]"
)
_FIRST_CARD_LINK_SELECTOR = (
    "div.employer-block a[href*='/job'], div.opportunity-card a[href*='/job'], "
    "div[data-opportunity-id] a[href], div[data-job-id] a[href], a.employer-job-name"
)
_PROMPT_SELECTOR = (
    ".question-title, .question, .question-text, .quesText, legend, "
    "p.prompt, h3.question, h4.question, label.question-label"
)
_CLOSE_SELECTORS = (
    "button[aria-label='Close']",
    "button.close",
    ".close-modal",
    ".modal-close",
    "button:has-text('Cancel')",
    "button:has-text('Close')",
)

_SUCCESS_TEXT = re.compile(
    r"^\s*(?:(?:you have |you've )?(?:successfully applied|applied successfully)"
    r"|(?:your )?application (?:has been |was )?(?:successfully )?(?:submitted|sent)"
    r"|thank you for applying)\b[^?]*$",
    re.IGNORECASE,
)
_APPLIED_LABEL = re.compile(r"^\s*(?:already\s+)?applied\s*$", re.IGNORECASE)
_POSTED_FALLBACK_RE = re.compile(
    r"\b(?:just now|today|yesterday|few (?:sec|min|hour|hr)s? ago|\d+\s*\+?\s*(?:min|hr|hour|day|week|month)s?\s*ago)\b",
    re.IGNORECASE,
)
_BLOCK_TITLE_RE = re.compile(
    r"access denied|just a moment|attention required|verify you are human|captcha|too many requests",
    re.IGNORECASE,
)

# Generic role-level and employment words excluded when matching curated feed cards to user keywords.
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


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[a-z0-9+#]+", (text or "").lower())


def extract_job_id_from_url(url: str) -> str:
    """Extract Instahyre numeric job/opportunity ID from a job URL."""
    if not url:
        return ""
    parts = urlsplit(url)
    query_params = {k.lower(): v[0] for k, v in parse_qs(parts.query).items() if v}
    for key in ("job_id", "jobid", "opportunity_id", "id"):
        val = query_params.get(key, "")
        if val.isdigit():
            return val
    # Typical URL: /job-312450-senior-frontend-engineer-at-razorpay/
    match = re.search(r"/job-(\d+)(?:-|/|$)", parts.path, re.IGNORECASE)
    if match:
        return match.group(1)
    # Alternate URL: /candidate/opportunities/312450/ or #job-312450
    for target in (parts.path, parts.fragment):
        alt = re.search(r"(?:job|opportunit(?:y|ies))[-/](\d+)", target, re.IGNORECASE)
        if alt:
            return alt.group(1)
    digits = re.search(r"(\d{5,})", parts.path)
    return digits.group(1) if digits else ""


def matches_location_filter(job_location: str, target_locations: tuple[str, ...]) -> bool:
    """Return True when a curated Instahyre card's location matches the configured cities."""
    targets = [loc.strip().lower() for loc in target_locations if loc.strip()]
    if not targets:
        return True
    loc_text = re.sub(r"\s+", " ", (job_location or "").strip().lower())
    if not loc_text or "pan india" in loc_text or "anywhere" in loc_text:
        return True
    for target in targets:
        aliases = _CITY_ALIASES.get(target, (target,))
        if any(alias in loc_text for alias in aliases):
            return True
    return False


def matches_query_filter(
    title: str,
    skills: tuple[str, ...],
    summary: str,
    queries: tuple[str, ...],
) -> str | None:
    """Return the first configured keyword matching a curated feed card, or None if unrelated."""
    active_queries = [q.strip() for q in queries if q.strip()]
    if not active_queries:
        return "Instahyre feed"

    combined = " ".join([title or "", " ".join(skills), summary or ""]).lower()
    combined_norm = re.sub(r"\s+", " ", combined).strip()
    card_tokens = set(_tokenize(combined_norm))

    for query in active_queries:
        q_norm = re.sub(r"\s+", " ", query.lower()).strip()
        if q_norm and q_norm in combined_norm:
            return query

        if "full stack" in q_norm or "fullstack" in q_norm:
            if "fullstack" in card_tokens or "full-stack" in combined_norm or (
                "full" in card_tokens and "stack" in card_tokens
            ):
                return query

        all_tokens = _tokenize(q_norm)
        distinctive = [tok for tok in all_tokens if tok not in _GENERIC_QUERY_TOKENS and len(tok) >= 2]
        if distinctive:
            if any(tok in card_tokens for tok in distinctive):
                return query
        elif all_tokens and all(tok in card_tokens for tok in all_tokens):
            return query

    return None


def _is_disabled_control(locator: Locator) -> bool:
    try:
        if locator.get_attribute("disabled") is not None:
            return True
        if (locator.get_attribute("aria-disabled") or "").strip().lower() == "true":
            return True
        return "disabled" in (locator.get_attribute("class") or "").lower()
    except Exception:
        return False


def _is_apply_api_success(url: str, method: str, status: int) -> bool:
    """Return True when an Instahyre POST/PUT apply API call succeeded."""
    if method.upper() not in ("POST", "PUT") or status not in (200, 201):
        return False
    path = (urlsplit(url or "").path or "").lower()
    if any(bad in path for bad in ("not_interested", "not-interested", "decline", "reject", "withdraw")):
        return False
    return any(
        token in path
        for token in (
            "/apply",
            "/candidate_opportunity",
            "/candidate-opportunity",
            "/candidate_apply",
            "/express_interest",
        )
    )


def _has_challenge_widget(page: Page) -> bool:
    try:
        challenge = page.locator(
            "iframe[src*='turnstile' i], iframe[src*='recaptcha' i], iframe[src*='hcaptcha' i], #cf-challenge-running"
        )
        return challenge.count() > 0
    except Exception:
        return False


def _extract_key_skills(page: Page) -> list[str]:
    try:
        texts = page.locator(
            ".skills-section li, .tags li, .job-skills li, [class*='skill' i] span, [class*='skill' i] a"
        ).all_inner_texts()
    except Exception as exc:
        logger.debug("Could not read Instahyre key skills: %s", exc)
        return []
    return list(dict.fromkeys(text.strip() for text in texts if text.strip() and len(text.strip()) <= 60))


def _extract_description(page: Page) -> str:
    selectors = (
        "#job-description",
        ".job-description",
        "[class*='job-description' i]",
        "[class*='jobDescription' i]",
        ".opportunity-description",
        "main",
    )
    for sel in selectors:
        try:
            loc = page.locator(sel).first
            if loc.count() > 0:
                text = (loc.inner_text(timeout=2_000) or "").strip()
                if len(text) >= 80:
                    return text
        except Exception:
            continue
    try:
        return (page.locator("body").inner_text(timeout=2_000) or "").strip()
    except Exception:
        return ""


def extract_job_description_from_page(page: Page, max_chars: int = 4000) -> str:
    """Extract key skills (on the first line, when shown) and description from an Instahyre job page."""
    skills = _extract_key_skills(page)
    prefix = f"{KEY_SKILLS_PREFIX}{', '.join(skills)}\n" if skills else ""
    return (prefix + _extract_description(page))[:max_chars]


def _confirmation_signals(page: Page) -> set[str]:
    """Return which on-page signs of a submitted application are currently visible."""
    candidates = {
        "message": page.get_by_text(_SUCCESS_TEXT),
        "button": page.locator(f"button:not({_OTHER_JOBS})").filter(has_text=_APPLIED_LABEL),
        "label": page.locator(f"span:not({_OTHER_JOBS})").filter(has_text=_APPLIED_LABEL),
        "marker": page.locator(
            f":is(#already-applied, .already-applied, .applied-badge, "
            f"[class*='apply-success' i], [class*='appliedSuccess' i]):not({_OTHER_JOBS})"
        ),
    }
    found: set[str] = set()
    for name, locator in candidates.items():
        try:
            if locator.locator("visible=true").count() > 0:
                found.add(name)
        except Exception as exc:
            logger.debug("Could not check Instahyre confirmation signal '%s': %s", name, exc)
    return found


def _find_apply_button(page: Page) -> tuple[Locator | None, str]:
    """Locate the primary Apply / Interested / External / Already Applied button."""
    primary = page.locator(
        f":is(button#apply-button, button.apply-btn, button.opportunity-apply-btn, "
        f"button[data-testid='apply-button'], button[ng-click*='apply' i]):not({_OTHER_JOBS})"
    ).first
    try:
        primary.wait_for(state="visible", timeout=2_000)
        return primary, (primary.inner_text() or "").strip()
    except Exception as exc:
        logger.debug("No primary Instahyre apply button, trying other layouts: %s", exc)

    selectors = (
        f"button:not({_OTHER_JOBS}):has-text('Apply on company site')",
        f"a:not({_OTHER_JOBS}):has-text('Apply on company site')",
        f"button:not({_OTHER_JOBS}):has-text('Apply Now')",
        f"button:not({_OTHER_JOBS}):has-text('Apply')",
        f"button:not({_OTHER_JOBS}):has-text('Interested')",
    )
    for selector in selectors:
        matches = page.locator(selector)
        try:
            count = min(matches.count(), 8)
        except Exception:
            continue
        for idx in range(count):
            loc = matches.nth(idx)
            try:
                if loc.is_visible(timeout=1_000):
                    txt = (loc.inner_text() or "").strip()
                    if "not interested" in txt.lower():
                        continue
                    return loc, txt
            except Exception:
                continue

    already_applied = (
        page.locator(f":is(span, button, .applied-badge, #already-applied):not({_OTHER_JOBS})")
        .filter(has_text=_APPLIED_LABEL)
        .first
    )
    try:
        if already_applied.is_visible(timeout=1_500):
            txt = (already_applied.inner_text() or "").strip()
            if _APPLIED_LABEL.match(txt):
                return already_applied, txt
    except Exception:
        pass

    return None, ""


def _find_apply_modal(page: Page) -> Locator | None:
    """Return an active Instahyre confirmation or screening modal, ignoring unrelated popups."""
    specific = page.locator(
        "[class*='apply-modal' i], [class*='applyModal' i], [class*='questionnaire' i], .modal-dialog:visible"
    ).first
    try:
        if specific.is_visible(timeout=2_500):
            if (
                specific.locator(
                    f"input, textarea, select, {_PROMPT_SELECTOR}, "
                    "button:has-text('Apply'), button:has-text('Confirm'), button:has-text('Submit')"
                ).count()
                > 0
            ):
                return specific
    except Exception:
        pass

    dialog = page.locator("div[role='dialog']:visible").first
    try:
        if dialog.count() > 0 and dialog.is_visible(timeout=500):
            if (
                dialog.locator(
                    f"input, textarea, select, {_PROMPT_SELECTOR}, "
                    "button:has-text('Apply'), button:has-text('Confirm'), button:has-text('Submit')"
                ).count()
                > 0
            ):
                return dialog
    except Exception:
        pass
    return None


class InstahyrePortal:
    """JobPortal adapter for Instahyre.com curated opportunities."""

    capabilities: PortalCapabilities = INSTAHYRE_CAPABILITIES

    def is_portal_url(self, url: str) -> bool:
        return host_matches(url, self.capabilities.allowed_hosts)

    def is_login_url(self, url: str) -> bool:
        path = (urlsplit(url or "").path or "").lower().rstrip("/")
        return (
            "/login" in path
            or "/signin" in path
            or "/accounts/login" in path
            or path.endswith("/register")
            or path.endswith("/signup")
        )

    def is_access_denied(self, page: Page, status: int | None = None) -> bool:
        if status in (403, 429):
            return True
        if _BLOCK_TITLE_RE.search(page.title() or ""):
            return True
        return _has_challenge_widget(page)

    def verify_session(self, page: Page) -> bool:
        """Open the Instahyre candidate opportunities feed and verify the user stays logged in."""
        logger.info("Verifying Instahyre session at %s", INSTAHYRE_OPPORTUNITIES_URL)
        response = page.goto(INSTAHYRE_OPPORTUNITIES_URL, wait_until="domcontentloaded")
        try:
            page.wait_for_load_state("networkidle", timeout=10_000)
        except Exception:
            logger.debug("Instahyre opportunities page kept loading; checking URL anyway.")

        if self.is_access_denied(page, response.status if response else None):
            raise SiteBlockedError("Instahyre refused access or asked for verification. Wait before trying again.")

        path = (urlsplit(page.url).path or "").lower()
        if not self.is_portal_url(page.url) or self.is_login_url(page.url):
            logger.warning("Not logged in to Instahyre.")
            return False
        if "/candidate/" not in path:
            logger.warning("Instahyre redirected away from candidate feed (%s).", page.url)
            return False
        logger.info("Instahyre session verified.")
        return True

    def refresh_profile(self, page: Page, *, dry_run: bool = False) -> bool:
        """Instahyre does not use a manual profile bump flow."""
        logger.debug("Profile refresh is not supported on Instahyre (dry_run=%s).", dry_run)
        return False

    def _advance_feed_page(self, page: Page) -> bool:
        """Click Next or Load More to load additional curated opportunities."""
        control = page.locator(
            "button:has-text('Next'), a:has-text('Next'), "
            "button:has-text('Load more'), button:has-text('Load More'), "
            "button[aria-label*='Next' i], a[aria-label*='Next' i]"
        ).last
        if control.count() == 0 or _is_disabled_control(control):
            return False
        try:
            before_count = page.locator(_CARD_SELECTOR).count()
            first_link = page.locator(_FIRST_CARD_LINK_SELECTOR).first
            before_href = first_link.get_attribute("href") if first_link.count() > 0 else ""
            control.click(timeout=5_000)
            page.wait_for_function(
                "([cardSel, linkSel, beforeCount, beforeHref]) => {"
                "  const cards = document.querySelectorAll(cardSel);"
                "  if (cards.length > beforeCount) return true;"
                "  const a = document.querySelector(linkSel);"
                "  return Boolean(a && beforeHref && a.getAttribute('href') !== beforeHref);"
                "}",
                arg=[_CARD_SELECTOR, _FIRST_CARD_LINK_SELECTOR, before_count, before_href or ""],
                timeout=10_000,
            )
        except PlaywrightTimeoutError:
            return False
        human_delay(2.0, 3.5)
        return True

    def _scrape_feed_cards(
        self,
        page: Page,
        search_cfg: SearchConfig,
        *,
        max_age_hours: float | None = None,
    ) -> list[JobListing]:
        card_selectors = (
            "div.employer-block",
            "div.opportunity-card",
            "article.opportunity-card",
            "div[data-opportunity-id]",
            "div[data-job-id]",
            "article[data-job-id]",
        )
        cards = None
        for selector in card_selectors:
            loc = page.locator(selector)
            if loc.count() > 0:
                cards = loc
                break
        if cards is None:
            return []

        listings: list[JobListing] = []
        count = cards.count()
        for idx in range(count):
            card = cards.nth(idx)
            try:
                # Skip cards explicitly marked Applied inside the feed.
                if card.locator("span, button, .applied-badge").filter(has_text=_APPLIED_LABEL).count() > 0:
                    continue

                raw_id = (
                    card.get_attribute("data-opportunity-id")
                    or card.get_attribute("data-job-id")
                    or card.get_attribute("id")
                    or ""
                ).strip()

                title_link = card.locator(
                    "a.employer-job-name, .employer-job-name a, .job-title a, a[href*='/job-'], a[href*='/candidate/opportunities/']"
                ).first
                if title_link.count() == 0:
                    continue

                title = (title_link.inner_text() or "").strip()
                href = (title_link.get_attribute("href") or "").strip()
                if not title:
                    continue
                if href.startswith("/"):
                    href = f"https://www.instahyre.com{href}"

                if not raw_id or not raw_id.isdigit():
                    raw_id = extract_job_id_from_url(href) or re.sub(r"[^0-9]", "", raw_id)
                if not raw_id:
                    continue
                if not href:
                    href = f"https://www.instahyre.com/job-{raw_id}/"

                company_el = card.locator(
                    ".company-name, .employer-company-name, [class*='company-name' i], [class*='companyName' i]"
                ).first
                company = (company_el.inner_text() if company_el.count() > 0 else "").strip() or "Unknown"

                # Instahyre often renders "Company - Role" inside one title heading when no company element is separate.
                if company == "Unknown" and " - " in title:
                    maybe_company, maybe_title = title.split(" - ", 1)
                    if maybe_company.strip() and maybe_title.strip():
                        company, title = maybe_company.strip(), maybe_title.strip()

                loc_el = card.locator(
                    ".job-locations, .employer-locations, [class*='location' i]"
                ).first
                location = (loc_el.inner_text() if loc_el.count() > 0 else "").strip()

                exp_el = card.locator(".job-experience, [class*='experience' i]").first
                experience = (exp_el.inner_text() if exp_el.count() > 0 else "").strip()

                if max_age_hours is not None:
                    post_el = card.locator(".posted-date, .posted-on, [class*='posted' i]").first
                    posted_text = (post_el.inner_text() if post_el.count() > 0 else "").strip()
                    if not posted_text:
                        fallback = _POSTED_FALLBACK_RE.search((card.inner_text() or "").strip())
                        posted_text = fallback.group(0) if fallback else ""
                    if posted_text:
                        posted_hours = parse_posted_age_hours(posted_text)
                        if posted_hours is not None and posted_hours > max_age_hours:
                            continue

                skills = tuple(
                    dict.fromkeys(
                        text.strip()
                        for text in card.locator(".tags li, .skills li, .skill-tag, [class*='skill' i] span").all_inner_texts()
                        if text.strip()
                    )
                )
                summary_el = card.locator(".job-description, .employer-details, [class*='description' i]").first
                summary = (summary_el.inner_text() if summary_el.count() > 0 else "").strip()

                if not matches_location_filter(location, search_cfg.locations):
                    continue
                matched_query = matches_query_filter(title, skills, summary, search_cfg.queries)
                if matched_query is None:
                    continue

                listings.append(
                    JobListing(
                        job_id=make_job_id("instahyre", raw_id),
                        title=title,
                        company=company,
                        location=location,
                        experience=experience,
                        url=href,
                        query=matched_query,
                        skills=skills,
                        summary=summary[:500],
                        platform="instahyre",
                        external_job_id=raw_id,
                    )
                )
            except Exception as exc:
                logger.debug("Failed to parse Instahyre card #%d: %s", idx, exc)
                continue

        return listings

    def collect_jobs(
        self,
        page: Page,
        search_cfg: SearchConfig,
        *,
        should_stop: Callable[[], bool] = lambda: False,
    ) -> list[JobListing]:
        seen_ids: set[str] = set()
        collected: list[JobListing] = []
        max_age_hours = float(search_cfg.freshness_value) * (1 if search_cfg.freshness_unit == "hours" else 24)
        max_pages = max(1, int(search_cfg.max_pages_per_query))

        for page_num in range(1, max_pages + 1):
            if should_stop():
                return collected
            logger.info("Scanning Instahyre curated feed [page %d/%d]", page_num, max_pages)
            response = None
            if page_num == 1:
                response = page.goto(INSTAHYRE_OPPORTUNITIES_URL, wait_until="domcontentloaded")
                human_delay(2.0, 3.5)
            elif not self._advance_feed_page(page):
                logger.info("No more Instahyre feed pages.")
                break

            if self.is_login_url(page.url):
                raise SessionExpiredError("Instahyre logged you out while reading the feed. Log in again.")
            if self.is_access_denied(page, response.status if response else None):
                raise SiteBlockedError("Instahyre refused access or asked for verification. Wait before trying again.")

            try:
                page.locator(_CARD_SELECTOR).first.wait_for(state="visible", timeout=8_000)
            except Exception:
                logger.info("No Instahyre opportunity cards rendered on page %d.", page_num)
                break

            for item in self._scrape_feed_cards(page, search_cfg, max_age_hours=max_age_hours):
                if item.job_id not in seen_ids:
                    seen_ids.add(item.job_id)
                    collected.append(item)

        return collected

    def _open_job(self, page: Page, job: JobListing) -> tuple[ApplyOutcome | None, Locator | None, str]:
        logger.info("Opening Instahyre job %s: %s @ %s", job.job_id, job.title, job.company)
        status_code: int | None = None
        try:
            resp = page.goto(job.url, wait_until="commit", timeout=20_000)
            status_code = resp.status if resp else None
        except Exception as nav_err:
            err_msg = str(nav_err)
            if "ERR_ABORTED" not in err_msg and "net::" not in err_msg:
                raise
            human_delay(1.5, 2.5)
            if not self.is_login_url(page.url) and not self.is_portal_url(page.url):
                return ApplyOutcome("failed", f"Navigation aborted and landed off-Instahyre: {page.url}"), None, ""
        human_delay(2.0, 3.5)

        if self.is_login_url(page.url):
            raise SessionExpiredError("Instahyre logged you out. Log in again to continue.")
        if self.is_access_denied(page, status_code):
            logger.warning("Instahyre refused access to job %s.", job.job_id)
            return ApplyOutcome("blocked", "Instahyre refused access or asked for verification"), None, ""

        btn, btn_text = _find_apply_button(page)
        if btn is None:
            if _confirmation_signals(page):
                return ApplyOutcome("already_applied_on_site", "Already applied"), None, ""
            return ApplyOutcome("failed", "Apply button not found"), None, ""

        if re.search(r"\b(login|log in|register|sign in|sign up)\b", btn_text, re.IGNORECASE):
            raise SessionExpiredError("Instahyre is asking you to log in before applying.")

        if _APPLIED_LABEL.match(btn_text.strip()):
            return ApplyOutcome("already_applied_on_site", "Button indicates already applied"), None, ""

        if is_external_apply_label(btn_text):
            return ApplyOutcome("skipped_external", btn_text), None, ""

        return None, btn, btn_text

    def _tolerate_page_errors(self, job: JobListing, action: Callable[[], ApplyOutcome]) -> ApplyOutcome:
        try:
            return action()
        except (SessionExpiredError, SiteBlockedError):
            raise
        except Exception as exc:
            check_stop()
            logger.warning("Unhandled exception on Instahyre job %s (%s @ %s): %s", job.job_id, job.title, job.company, exc)
            return ApplyOutcome(status="failed", reason=str(exc)[:200])

    def check_job(self, page: Page, job: JobListing) -> ApplyOutcome:
        """Open an Instahyre opportunity without clicking Apply and extract its description."""

        def check() -> ApplyOutcome:
            early, _btn, btn_text = self._open_job(page, job)
            if early:
                return early
            try:
                description = extract_job_description_from_page(page)
            except Exception:
                description = ""
            return ApplyOutcome("ready", f"Direct Apply verified ({btn_text})", description=description)

        return self._tolerate_page_errors(job, check)

    def _apply_unsafe(
        self,
        page: Page,
        job: JobListing,
        solver: QuestionnaireSolver,
        *,
        dry_run: bool = False,
        match_score: int | None = None,
        on_submit: Callable[[], None] = lambda: None,
    ) -> ApplyOutcome:
        applied_network = {"applied": False}
        signals_before: set[str] = set()
        clicked_apply = False
        job_description = ""

        def _on_response(response) -> None:
            try:
                if _is_apply_api_success(response.url, response.request.method, response.status):
                    applied_network["applied"] = True
            except Exception:
                pass

        page.on("response", _on_response)

        def is_confirmed_applied() -> bool:
            return applied_network["applied"] or bool(_confirmation_signals(page) - signals_before)

        def settle_and_return(status: str, reason: str) -> ApplyOutcome:
            try:
                page.remove_listener("response", _on_response)
            except Exception:
                pass
            if status == "applied":
                try:
                    page.wait_for_load_state("domcontentloaded", timeout=4_000)
                except Exception:
                    pass
            if match_score is not None:
                reason = f"[{match_score}% Match] {reason}".strip()
            return ApplyOutcome(status=status, reason=reason, match_score=match_score, description=job_description)

        try:
            early, btn, btn_text = self._open_job(page, job)
            if early or btn is None:
                return settle_and_return(early.status, early.reason) if early else settle_and_return("failed", "Apply button not found")
            try:
                job_description = extract_job_description_from_page(page)
            except Exception:
                job_description = ""

            if dry_run:
                logger.info("[DRY-RUN] Verified Instahyre Apply button ('%s') for %s; not clicking submit.", btn_text, job.job_id)
                return settle_and_return("dry_run", f"Direct Apply verified ({btn_text})")

            signals_before = _confirmation_signals(page)
            check_stop()
            on_submit()
            clicked_apply = True
            safe_click(btn)
            human_delay(1.8, 3.0)

            if not self.is_portal_url(page.url):
                return settle_and_return("skipped_external", f"Redirected to external URL: {page.url}")

            if is_confirmed_applied():
                return settle_and_return("applied", "Instant apply succeeded")

            modal = _find_apply_modal(page)
            if modal is None:
                if is_confirmed_applied():
                    return settle_and_return("applied", "Instant apply succeeded")
                return settle_and_return("unconfirmed", "Clicked Apply but saw no confirmation")

            last_question_sig: tuple[str, str, tuple[str, ...]] | None = None
            for step in range(12):
                if is_confirmed_applied():
                    return settle_and_return("applied", f"Submitted after {step} question(s)")

                question, target = extract_question_from_container(
                    modal,
                    _PROMPT_SELECTOR,
                    disallowed_prompts=DEFAULT_DISALLOWED_PROMPTS,
                )
                if question is None or target is None:
                    # Pure confirmation modal (e.g., "Confirm Application" -> "Apply" / "Confirm").
                    confirm_btn = modal.locator(
                        "button:has-text('Confirm'), button:has-text('Apply'), button:has-text('Submit'), button:has-text('Save')"
                    ).first
                    if confirm_btn.count() > 0 and confirm_btn.is_visible(timeout=1_000):
                        safe_click(confirm_btn)
                        human_delay(1.8, 3.0)
                    for _ in range(3):
                        if is_confirmed_applied():
                            return settle_and_return("applied", f"Submitted after {step} question(s)")
                        human_delay(1.0, 1.5)
                    break

                question_sig = (question.prompt, question.input_type, tuple(question.options))
                if question_sig == last_question_sig:
                    logger.warning("Instahyre modal stuck on repeated prompt for %s: '%s'", job.job_id, question.prompt)
                    break
                last_question_sig = question_sig

                try:
                    resolution = solver.solve(question)
                except AiLimitError as exc:
                    close_container_safely(page, modal, _CLOSE_SELECTORS)
                    return settle_and_return("ai_limit", f"{exc}: could not answer '{question.prompt[:80]}'. Apply yourself from Action required.")
                if resolution.answer is None:
                    close_container_safely(page, modal, _CLOSE_SELECTORS)
                    return settle_and_return("skipped_unknown_question", f"Unknown question: {question.prompt}")

                if not fill_question_answer(modal, question, target, resolution.answer):
                    close_container_safely(page, modal, _CLOSE_SELECTORS)
                    return settle_and_return("failed", f"Failed to fill input for: {question.prompt}")

                human_delay(1.0, 2.0)
                next_btn = modal.locator(
                    "button:has-text('Next'), button:has-text('Continue'), button:has-text('Confirm'), button:has-text('Submit'), button:has-text('Apply'), button:has-text('Save')"
                ).first
                if next_btn.count() > 0 and next_btn.is_visible(timeout=1_500):
                    safe_click(next_btn)
                else:
                    try:
                        target.press("Enter")
                    except Exception:
                        page.keyboard.press("Enter")
                human_delay(1.5, 2.5)

                if is_confirmed_applied():
                    return settle_and_return("applied", f"Submitted after {step + 1} question(s)")

            for _ in range(3):
                if is_confirmed_applied():
                    return settle_and_return("applied", "Application confirmed")
                human_delay(1.0, 1.5)

            close_container_safely(page, modal, _CLOSE_SELECTORS)
            return settle_and_return("unconfirmed", "Opened apply modal but saw no confirmation")
        except (Exception, RunStopped) as exc:
            if not clicked_apply:
                try:
                    page.remove_listener("response", _on_response)
                except Exception:
                    pass
                raise
            if isinstance(exc, RunStopped):
                for _ in range(5):
                    if is_confirmed_applied():
                        return settle_and_return("applied", "Applied just before you pressed Stop")
                    page.wait_for_timeout(250)
                return settle_and_return("unconfirmed", "Stopped before Instahyre confirmed it")
            logger.warning("Error after clicking Apply on Instahyre job %s: %s", job.job_id, exc)
            return settle_and_return("unconfirmed", f"Error after clicking Apply: {str(exc)[:150]}")

    def apply_to_job(
        self,
        page: Page,
        job: JobListing,
        solver: QuestionnaireSolver,
        *,
        dry_run: bool = False,
        match_score: int | None = None,
        on_submit: Callable[[], None] = lambda: None,
    ) -> ApplyOutcome:
        return self._tolerate_page_errors(
            job,
            lambda: self._apply_unsafe(
                page,
                job,
                solver,
                dry_run=dry_run,
                match_score=match_score,
                on_submit=on_submit,
            ),
        )
