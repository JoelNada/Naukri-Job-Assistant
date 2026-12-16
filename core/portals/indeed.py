"""Indeed India (in.indeed.com + smartapply.indeed.com) adapter implementing the JobPortal protocol."""

from __future__ import annotations

import logging
import re
from typing import Callable
from urllib.parse import parse_qs, quote_plus, urlsplit

from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

from core.ai import AiLimitError
from core.browser import SessionExpiredError, SiteBlockedError, human_delay
from core.form_filler import (
    DEFAULT_DISALLOWED_PROMPTS,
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

INDEED_LOGIN_URL = "https://secure.indeed.com/auth"
INDEED_MYJOBS_URL = "https://in.indeed.com/myjobs"
INDEED_FRESHNESS_BUCKETS = (1, 3, 7, 14)

INDEED_CAPABILITIES = PortalCapabilities(
    id="indeed",
    display_name="Indeed",
    login_url=INDEED_LOGIN_URL,
    allowed_hosts=("indeed.com", "in.indeed.com", "smartapply.indeed.com", "profile.indeed.com"),
    discovery_mode="search",
    login_mode="plain_browser",
    supports_profile_refresh=False,
    default_daily_cap=15,
    default_delay_range=(20.0, 40.0),
    implemented=True,
)

# Sections listing other jobs whose "Applied" badges do not belong to the active job.
_OTHER_JOBS = (
    "aside *, [class*='similar' i] *, [class*='recommend' i] *, [class*='related' i] *, "
    "[class*='other-job' i] *, [role='dialog'] *"
)
_CARD_SELECTOR = "div.job_seen_beacon, li.css-1ac2h1w, div[data-jk], a[data-jk]"
_FIRST_CARD_LINK_SELECTOR = (
    "div.job_seen_beacon a[data-jk], div.job_seen_beacon h2 a, "
    "div[data-jk] a, a[data-jk]"
)
_QUESTION_ITEM_SELECTOR = ".ia-Questions-item, [data-testid='question-item'], .ia-Question"
_PROMPT_SELECTOR = (
    ".ia-Question-label, .question-title, .question, legend, p.prompt, label.question-label"
)
_FALLBACK_ITEM_LABEL_SELECTOR = "label:first-of-type"

_SUCCESS_TEXT = re.compile(
    r"^\s*(?:(?:your )?application (?:has been |was )?(?:successfully )?(?:submitted|sent)"
    r"|(?:you have |you've )?(?:successfully applied|applied successfully)"
    r"|application submitted)\b[^?]*$",
    re.IGNORECASE,
)
_APPLIED_LABEL = re.compile(r"^\s*(?:already\s+)?applied\s*$", re.IGNORECASE)
_POSTED_FALLBACK_RE = re.compile(
    r"\b(?:just posted|just now|today|yesterday|active \d+ days? ago|"
    r"\d+\s*\+?\s*(?:min|hr|hour|day|week|month)s?\s*ago)\b",
    re.IGNORECASE,
)
_BLOCK_TITLE_RE = re.compile(
    r"access denied|just a moment|attention required|additional verification|"
    r"security check|verify you are human|captcha|blocked|too many requests",
    re.IGNORECASE,
)
_NON_QUESTION_STEP_RE = re.compile(
    r"\b(add a resume|choose a resume|resume for the employer|contact information|"
    r"review your application|relevant experience|work experience|supporting documents)\b",
    re.IGNORECASE,
)
_EXTERNAL_ONLY_RE = re.compile(r"\b(apply on company site|apply on employer site|external site|company website)\b", re.IGNORECASE)


def _freshness_bucket(days: int) -> int:
    """Map an arbitrary day count onto Indeed's fromage filter buckets."""
    wanted = max(1, int(days))
    for bucket in INDEED_FRESHNESS_BUCKETS:
        if wanted <= bucket:
            return bucket
    return INDEED_FRESHNESS_BUCKETS[-1]


def build_search_url(
    query: str,
    location: str = "",
    *,
    freshness_days: int = 2,
) -> str:
    """Construct an Indeed India job search URL for one query and optional city."""
    params = [f"q={quote_plus(query.strip())}"]
    if location.strip():
        params.append(f"l={quote_plus(location.strip())}")
    params.append(f"fromage={_freshness_bucket(freshness_days)}")
    return f"https://in.indeed.com/jobs?{'&'.join(params)}"


def extract_job_id_from_url(url: str) -> str:
    """Extract Indeed's job key (jk / vjk) from a job URL."""
    if not url:
        return ""
    parts = urlsplit(url)
    query_params = {k.lower(): v[0] for k, v in parse_qs(parts.query).items() if v}
    for key in ("jk", "vjk", "fccid"):
        val = query_params.get(key, "").strip()
        if val and re.fullmatch(r"[A-Za-z0-9_-]{6,32}", val):
            return val
    match = re.search(r"/viewjob/([A-Za-z0-9_-]{6,32})", parts.path, re.IGNORECASE)
    return match.group(1) if match else ""


def _parse_indeed_posted_hours(text: str) -> float | None:
    low = (text or "").strip().lower()
    if "just posted" in low:
        return 0.0
    return parse_posted_age_hours(text)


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
    """Return True only when an Indeed final application submission API call succeeded."""
    if method.upper() not in ("POST", "PUT") or status not in (200, 201):
        return False
    path = (urlsplit(url or "").path or "").lower()
    if any(bad in path for bad in ("continue", "resume", "validate", "draft", "save-progress", "analytics", "log")):
        return False
    return any(
        token in path
        for token in (
            "/submitapplication",
            "/submit-application",
            "/apply/submit",
            "/indeedapply/submit",
            "/post-apply",
        )
    )


def _is_confirmation_url(url: str) -> bool:
    parts = urlsplit(url or "")
    host = (parts.hostname or "").lower()
    path = (parts.path or "").lower()
    if not host_matches(url, INDEED_CAPABILITIES.allowed_hosts):
        return False
    if "smartapply" in host or "/indeedapply/" in path:
        return any(token in path for token in ("/post-apply", "/confirmation", "/applied"))
    return "/post-apply" in path


def _has_challenge_widget(page: Page) -> bool:
    try:
        challenge = page.locator(
            "iframe[src*='turnstile' i], iframe[src*='recaptcha' i], iframe[src*='hcaptcha' i], "
            "#cf-challenge-running, #challenge-running, .cf-turnstile, [data-testid='captcha-container']"
        )
        return challenge.count() > 0
    except Exception:
        return False


_NON_SKILL_METADATA_RE = re.compile(
    r"(?:[₹$€£]|\b(?:lpa|ctc|per\s+(?:year|month|hour|annum|week|day)|a\s+(?:year|month|week|day)|an\s+hour)\b"
    r"|\b(?:full[\s-]*time|part[\s-]*time|permanent|contract|temporary|internship|fresher|freelance)\b"
    r"|\b(?:day|night|morning|evening|rotational|flexible|fixed|us|uk)\s+shift\b"
    r"|\b(?:monday\s+to\s+friday|weekends?\s+only|weekend\s+availability)\b"
    r"|\b(?:remote|hybrid(?:\s+work)?|in[\s-]*person|on[\s-]*site|work\s+from\s+home)\b"
    r"|\b(?:health\s+insurance|life\s+insurance|provident\s+fund|paid\s+(?:sick\s+)?time(?:\s+off)?|"
    r"commuter\s+assistance|food\s+provided|cell\s+phone\s+reimbursement|internet\s+reimbursement)\b)",
    re.IGNORECASE,
)


def _is_non_skill_metadata(text: str) -> bool:
    """Return True when an Indeed metadata chip describes pay, shift, job type, or perks rather than a skill."""
    return bool(_NON_SKILL_METADATA_RE.search(text or ""))


def _extract_key_skills(page: Page) -> list[str]:
    try:
        texts = page.locator(
            "[data-testid='jobsearch-OtherJobDetailsContainer'] li, "
            "[class*='skill' i] span, .job-skills li"
        ).all_inner_texts()
    except Exception as exc:
        logger.debug("Could not read Indeed key skills: %s", exc)
        return []
    cleaned = [text.strip() for text in texts if text.strip() and len(text.strip()) <= 60]
    return list(dict.fromkeys(item for item in cleaned if not _is_non_skill_metadata(item)))


def _extract_description(page: Page) -> str:
    selectors = (
        "#jobDescriptionText",
        ".jobsearch-jobDescriptionText",
        "[data-testid='jobsearch-JobComponent-description']",
        "[class*='jobDescription' i]",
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


def extract_job_description_from_page(page: Page, max_chars: int = 5000) -> str:
    """Extract skills (when shown) and description from an Indeed job page."""
    skills = _extract_key_skills(page)
    prefix = f"{KEY_SKILLS_PREFIX}{', '.join(skills)}\n" if skills else ""
    return (prefix + _extract_description(page))[:max_chars]


def _confirmation_signals(page: Page) -> set[str]:
    """Return which on-page signs of a submitted Indeed application are currently visible."""
    found: set[str] = set()
    if _is_confirmation_url(page.url):
        found.add("url")

    candidates = {
        "message": page.get_by_text(_SUCCESS_TEXT),
        "button": page.locator(f"button:not({_OTHER_JOBS})").filter(has_text=_APPLIED_LABEL),
        "label": page.locator(f"span:not({_OTHER_JOBS})").filter(has_text=_APPLIED_LABEL),
        "marker": page.locator(
            f":is(#already-applied, .already-applied, .ia-PostApply-header, "
            f"[data-testid='post-apply-confirmation'], [class*='postApply' i]):not({_OTHER_JOBS})"
        ),
    }
    for name, locator in candidates.items():
        try:
            if locator.locator("visible=true").count() > 0:
                found.add(name)
        except Exception as exc:
            logger.debug("Could not check Indeed confirmation signal '%s': %s", name, exc)
    return found


def _find_apply_button(page: Page) -> tuple[Locator | None, str, bool]:
    """Locate the primary Indeed Apply / Company Site / Already Applied control.

    Returns ``(locator, text, is_external_control)``.
    """
    # Check explicit external company-site button/link first so we never mistake it for Indeed Apply.
    external = page.locator(
        f":is(#applyButtonLinkContainer a, #applyButtonLinkContainer button, "
        f"[data-testid='applyButtonLinkContainer'] a, [data-testid='applyButtonLinkContainer'] button, "
        f"a:has-text('Apply on company site'), button:has-text('Apply on company site')):not({_OTHER_JOBS})"
    ).first
    try:
        if external.is_visible(timeout=1_500):
            txt = (external.inner_text() or "").strip()
            if _EXTERNAL_ONLY_RE.search(txt) or (external.get_attribute("href") and not host_matches(external.get_attribute("href") or "", INDEED_CAPABILITIES.allowed_hosts)):
                return external, txt or "Apply on company site", True
    except Exception:
        pass

    primary = page.locator(
        f":is(button#indeedApplyButton, button.jobsearch-IndeedApplyButton-newDesign, "
        f"[data-testid='indeedApplyButton'] button, button[id*='indeedApplyButton']):not({_OTHER_JOBS})"
    ).first
    try:
        primary.wait_for(state="visible", timeout=2_000)
        return primary, (primary.inner_text() or "").strip(), False
    except Exception as exc:
        logger.debug("No primary Indeed Apply button, trying other layouts: %s", exc)

    selectors = (
        f"button:not({_OTHER_JOBS}):has-text('Apply now')",
        f"button:not({_OTHER_JOBS}):has-text('Apply Now')",
        f"button:not({_OTHER_JOBS}):has-text('Easily apply')",
        f"button:not({_OTHER_JOBS}):has-text('Apply')",
    )
    for selector in selectors:
        matches = page.locator(selector)
        try:
            count = min(matches.count(), 6)
        except Exception:
            continue
        for idx in range(count):
            loc = matches.nth(idx)
            try:
                if loc.is_visible(timeout=1_000):
                    txt = (loc.inner_text() or "").strip()
                    return loc, txt, is_external_apply_label(txt)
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
                return already_applied, txt, False
    except Exception:
        pass

    return None, "", False


def _wizard_container(page: Page) -> Locator | None:
    """Return the active Indeed SmartApply wizard root (full page or modal container)."""
    selectors = (
        ".ia-BasePage-content",
        ".ia-BasePage",
        "[data-testid='indeed-apply-wizard']",
        "form[class*='ia-' i]",
        "div[role='dialog']:visible",
    )
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            if loc.count() > 0 and loc.is_visible(timeout=1_500):
                return loc
        except Exception:
            continue
    if "smartapply" in (urlsplit(page.url).hostname or "").lower() or "/indeedapply/" in (urlsplit(page.url).path or "").lower():
        return page.locator("body")
    return None


def _wizard_heading(container: Locator) -> str:
    try:
        heading = container.locator("h1, h2, .ia-BasePage-heading").first
        if heading.count() > 0:
            return (heading.inner_text(timeout=1_000) or "").strip()
    except Exception:
        pass
    return ""


def _find_wizard_action_button(container: Locator) -> tuple[Locator | None, str, bool]:
    """Find the active SmartApply Submit or Continue button.

    Returns ``(locator, label, is_final_submit)``.
    """
    final_selectors = (
        "button:has-text('Submit your application')",
        "button:has-text('Submit application')",
        "button[data-testid='submit-application-button']",
        "button.ia-continueButton:has-text('Submit')",
    )
    for sel in final_selectors:
        loc = container.locator(sel).first
        try:
            if loc.count() > 0 and loc.is_visible(timeout=800) and not _is_disabled_control(loc):
                return loc, (loc.inner_text() or "").strip(), True
        except Exception:
            continue

    step_selectors = (
        "button:has-text('Review your application')",
        "button.ia-continueButton",
        "button[data-testid='continue-button']",
        "button:has-text('Continue')",
        "button:has-text('Next')",
        "button:has-text('Submit')",
    )
    for sel in step_selectors:
        loc = container.locator(sel).first
        try:
            if loc.count() > 0 and loc.is_visible(timeout=800) and not _is_disabled_control(loc):
                txt = (loc.inner_text() or "").strip()
                is_final = "submit" in txt.lower()
                return loc, txt, is_final
        except Exception:
            continue

    return None, "", False


class IndeedPortal:
    """JobPortal adapter for Indeed India (in.indeed.com + smartapply.indeed.com)."""

    capabilities: PortalCapabilities = INDEED_CAPABILITIES

    def is_portal_url(self, url: str) -> bool:
        return host_matches(url, self.capabilities.allowed_hosts)

    def is_login_url(self, url: str) -> bool:
        parts = urlsplit(url or "")
        host = (parts.hostname or "").lower()
        path = (parts.path or "").lower().rstrip("/")
        if host == "secure.indeed.com":
            return True
        return "/auth" in path or "/account/login" in path or "/login" in path or "/signin" in path

    def is_access_denied(self, page: Page, status: int | None = None) -> bool:
        if status in (403, 429):
            return True
        if _BLOCK_TITLE_RE.search(page.title() or ""):
            return True
        return _has_challenge_widget(page)

    def verify_session(self, page: Page) -> bool:
        """Open Indeed My Jobs and verify the user is signed in without a bot challenge."""
        logger.info("Verifying Indeed session at %s", INDEED_MYJOBS_URL)
        response = page.goto(INDEED_MYJOBS_URL, wait_until="domcontentloaded")
        try:
            page.wait_for_load_state("networkidle", timeout=10_000)
        except Exception:
            logger.debug("Indeed My Jobs kept loading; checking URL anyway.")

        if self.is_access_denied(page, response.status if response else None):
            raise SiteBlockedError("Indeed asked for verification (Cloudflare/CAPTCHA) or refused access. Wait before trying again.")

        path = (urlsplit(page.url).path or "").lower()
        if not self.is_portal_url(page.url) or self.is_login_url(page.url):
            logger.warning("Not logged in to Indeed.")
            return False
        if not any(seg in path for seg in ("/myjobs", "/applied", "/account", "/profile")):
            logger.warning("Indeed redirected away from My Jobs (%s).", page.url)
            return False
        logger.info("Indeed session verified.")
        return True

    def refresh_profile(self, page: Page, *, dry_run: bool = False) -> bool:
        """Indeed does not use a manual profile bump flow."""
        logger.debug("Profile refresh is not supported on Indeed (dry_run=%s).", dry_run)
        return False

    def _go_to_next_page(self, page: Page) -> bool:
        next_link = page.locator(
            "a[data-testid='pagination-page-next'], a[aria-label='Next Page'], "
            "a[aria-label='Next'], button[aria-label='Next Page'], a:has-text('Next')"
        ).last
        if next_link.count() == 0 or _is_disabled_control(next_link):
            return False
        try:
            first = page.locator(_FIRST_CARD_LINK_SELECTOR).first
            before = (first.get_attribute("data-jk") or first.get_attribute("href") or "") if first.count() > 0 else ""
            next_link.click(timeout=5_000)
            page.wait_for_function(
                "([selector, before]) => { const el = document.querySelector(selector); "
                "if (!el) return false; const cur = el.getAttribute('data-jk') || el.getAttribute('href') || ''; "
                "return Boolean(cur && cur !== before); }",
                arg=[_FIRST_CARD_LINK_SELECTOR, before],
                timeout=10_000,
            )
        except PlaywrightTimeoutError:
            return False
        human_delay(2.5, 4.5)
        return True

    def _scrape_cards_on_page(self, page: Page, query: str, max_age_hours: float | None = None) -> list[JobListing]:
        card_selectors = (
            "div.job_seen_beacon",
            "li.css-1ac2h1w",
            "div[data-jk]",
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
                title_link = card.locator("h2.jobTitle a, a.jcs-JobTitle, a[data-jk], h2 a").first
                if title_link.count() == 0:
                    continue

                title = (title_link.inner_text() or "").strip()
                href = (title_link.get_attribute("href") or "").strip()
                if href.startswith("/"):
                    href = f"https://in.indeed.com{href}"

                raw_id = (
                    card.get_attribute("data-jk")
                    or title_link.get_attribute("data-jk")
                    or extract_job_id_from_url(href)
                    or ""
                ).strip()
                if not raw_id:
                    continue
                canonical_url = f"https://in.indeed.com/viewjob?jk={raw_id}"

                company_el = card.locator(
                    "[data-testid='company-name'], span.companyName, .companyName"
                ).first
                company = (company_el.inner_text() if company_el.count() > 0 else "").strip() or "Unknown"

                loc_el = card.locator(
                    "[data-testid='text-location'], div.companyLocation, .companyLocation"
                ).first
                location = (loc_el.inner_text() if loc_el.count() > 0 else "").strip()

                if max_age_hours is not None:
                    post_el = card.locator(
                        "[data-testid='myJobsStateDate'], span.date, .date"
                    ).first
                    posted_text = (post_el.inner_text() if post_el.count() > 0 else "").strip()
                    if not posted_text:
                        fallback = _POSTED_FALLBACK_RE.search((card.inner_text() or "").strip())
                        posted_text = fallback.group(0) if fallback else ""
                    if posted_text:
                        posted_hours = _parse_indeed_posted_hours(posted_text)
                        if posted_hours is not None and posted_hours > max_age_hours:
                            continue

                summary_el = card.locator(".job-snippet, [class*='job-snippet' i], ul li").first
                summary = (summary_el.inner_text() if summary_el.count() > 0 else "").strip()

                listings.append(
                    JobListing(
                        job_id=make_job_id("indeed", raw_id),
                        title=title,
                        company=company,
                        location=location,
                        experience="",
                        url=canonical_url,
                        query=query,
                        summary=summary[:500],
                        platform="indeed",
                        external_job_id=raw_id,
                    )
                )
            except Exception as exc:
                logger.debug("Failed to parse Indeed card #%d: %s", idx, exc)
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
        searches = [(query, city) for query in search_cfg.queries for city in search_cfg.locations or ("",)]

        for query, city in searches:
            for page_num in range(1, search_cfg.max_pages_per_query + 1):
                if should_stop():
                    return collected
                logger.info("Searching Indeed [%s | %s | page %d]", query, city or "any city", page_num)
                response = None
                if page_num == 1:
                    url = build_search_url(query, city, freshness_days=search_cfg.freshness_days)
                    response = page.goto(url, wait_until="domcontentloaded")
                    human_delay(2.5, 4.5)
                elif not self._go_to_next_page(page):
                    logger.info("No more Indeed result pages for '%s'.", query)
                    break

                if self.is_login_url(page.url):
                    raise SessionExpiredError("Indeed logged you out during the search. Log in again.")
                if self.is_access_denied(page, response.status if response else None):
                    raise SiteBlockedError("Indeed asked for verification (Cloudflare/CAPTCHA) or refused access. Wait before trying again.")

                try:
                    page.locator(_CARD_SELECTOR).first.wait_for(state="visible", timeout=8_000)
                except Exception:
                    logger.info("No Indeed job cards rendered for '%s' page %d.", query, page_num)
                    break

                for item in self._scrape_cards_on_page(page, query, max_age_hours=max_age_hours):
                    if item.job_id not in seen_ids:
                        seen_ids.add(item.job_id)
                        collected.append(item)

        return collected

    def _open_job(self, page: Page, job: JobListing) -> tuple[ApplyOutcome | None, Locator | None, str]:
        logger.info("Opening Indeed job %s: %s @ %s", job.job_id, job.title, job.company)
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
                return ApplyOutcome("failed", f"Navigation aborted and landed off-Indeed: {page.url}"), None, ""
        human_delay(2.0, 3.5)

        if self.is_login_url(page.url):
            raise SessionExpiredError("Indeed logged you out. Log in again to continue.")
        if self.is_access_denied(page, status_code):
            logger.warning("Indeed refused access or asked for verification on job %s.", job.job_id)
            return ApplyOutcome("blocked", "Indeed asked for verification or refused access"), None, ""

        btn, btn_text, is_external = _find_apply_button(page)
        if btn is None:
            if _confirmation_signals(page):
                return ApplyOutcome("already_applied_on_site", "Already applied"), None, ""
            return ApplyOutcome("failed", "Apply button not found"), None, ""

        if re.search(r"\b(login|log in|register|sign in|sign up)\b", btn_text, re.IGNORECASE):
            raise SessionExpiredError("Indeed is asking you to log in before applying.")

        if _APPLIED_LABEL.match(btn_text.strip()):
            return ApplyOutcome("already_applied_on_site", "Button indicates already applied"), None, ""

        if is_external or is_external_apply_label(btn_text):
            return ApplyOutcome("skipped_external", btn_text or "Apply on company site"), None, ""

        return None, btn, btn_text

    def _tolerate_page_errors(self, job: JobListing, action: Callable[[], ApplyOutcome]) -> ApplyOutcome:
        try:
            return action()
        except (SessionExpiredError, SiteBlockedError):
            raise
        except Exception as exc:
            check_stop()
            logger.warning("Unhandled exception on Indeed job %s (%s @ %s): %s", job.job_id, job.title, job.company, exc)
            return ApplyOutcome(status="failed", reason=str(exc)[:200])

    def check_job(self, page: Page, job: JobListing) -> ApplyOutcome:
        """Open an Indeed job without clicking Apply and extract its description."""

        def check() -> ApplyOutcome:
            early, _btn, btn_text = self._open_job(page, job)
            if early:
                return early
            try:
                description = extract_job_description_from_page(page)
            except Exception:
                description = ""
            return ApplyOutcome("ready", f"Indeed Apply verified ({btn_text})", description=description)

        return self._tolerate_page_errors(job, check)

    def _answer_wizard_questions(
        self,
        container: Locator,
        solver: QuestionnaireSolver,
    ) -> tuple[str | None, str, tuple[str, ...]]:
        """Answer all screening questions visible on the current SmartApply wizard step.

        Returns ``(abort_status, abort_reason, answered_prompts)``.
        """
        items = container.locator(_QUESTION_ITEM_SELECTOR)
        item_count = items.count()
        prompts: list[str] = []

        if item_count > 0:
            for idx in range(item_count):
                item = items.nth(idx)
                question, target = extract_question_from_container(
                    item,
                    _PROMPT_SELECTOR,
                    disallowed_prompts=DEFAULT_DISALLOWED_PROMPTS,
                )
                if question is None or target is None:
                    question, target = extract_question_from_container(
                        item,
                        _FALLBACK_ITEM_LABEL_SELECTOR,
                        disallowed_prompts=DEFAULT_DISALLOWED_PROMPTS,
                    )
                if question is None or target is None:
                    continue
                prompts.append(question.prompt)
                try:
                    resolution = solver.solve(question)
                except AiLimitError as exc:
                    return "ai_limit", f"{exc}: could not answer '{question.prompt[:80]}'. Apply yourself from Action required.", tuple(prompts)
                if resolution.answer is None:
                    return "skipped_unknown_question", f"Unknown question: {question.prompt}", tuple(prompts)
                if not fill_question_answer(item, question, target, resolution.answer):
                    return "failed", f"Failed to fill input for: {question.prompt}", tuple(prompts)
            return None, "", tuple(prompts)

        heading = _wizard_heading(container)
        if _NON_QUESTION_STEP_RE.search(heading):
            return None, "", ()

        question, target = extract_question_from_container(
            container,
            _PROMPT_SELECTOR,
            disallowed_prompts=DEFAULT_DISALLOWED_PROMPTS,
        )
        if question is None or target is None:
            return None, "", ()
        prompts.append(question.prompt)
        try:
            resolution = solver.solve(question)
        except AiLimitError as exc:
            return "ai_limit", f"{exc}: could not answer '{question.prompt[:80]}'. Apply yourself from Action required.", tuple(prompts)
        if resolution.answer is None:
            return "skipped_unknown_question", f"Unknown question: {question.prompt}", tuple(prompts)
        if not fill_question_answer(container, question, target, resolution.answer):
            return "failed", f"Failed to fill input for: {question.prompt}", tuple(prompts)
        return None, "", tuple(prompts)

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
        popup_page: Page | None = None
        attached_pages: list[Page] = []

        def _on_response(response) -> None:
            try:
                if _is_apply_api_success(response.url, response.request.method, response.status):
                    applied_network["applied"] = True
            except Exception:
                pass

        def _attach(target_page: Page) -> None:
            if target_page not in attached_pages:
                target_page.on("response", _on_response)
                attached_pages.append(target_page)

        _attach(page)

        def is_confirmed_applied(active_page: Page) -> bool:
            if applied_network["applied"]:
                return True
            base = signals_before if active_page is page else set()
            return bool(_confirmation_signals(active_page) - base)

        def cleanup() -> None:
            for p in list(attached_pages):
                try:
                    p.remove_listener("response", _on_response)
                except Exception:
                    pass
            attached_pages.clear()
            if popup_page is not None:
                try:
                    if not popup_page.is_closed():
                        popup_page.close()
                except Exception:
                    pass

        def settle_and_return(status: str, reason: str, active_page: Page) -> ApplyOutcome:
            if status == "applied":
                try:
                    active_page.wait_for_load_state("domcontentloaded", timeout=4_000)
                except Exception:
                    pass
            cleanup()
            if match_score is not None:
                reason = f"[{match_score}% Match] {reason}".strip()
            return ApplyOutcome(status=status, reason=reason, match_score=match_score, description=job_description)

        active = page
        try:
            early, btn, btn_text = self._open_job(page, job)
            if early or btn is None:
                return settle_and_return(early.status, early.reason, active) if early else settle_and_return("failed", "Apply button not found", active)
            try:
                job_description = extract_job_description_from_page(page)
            except Exception:
                job_description = ""

            if dry_run:
                logger.info("[DRY-RUN] Verified Indeed Apply button ('%s') for %s; not clicking submit.", btn_text, job.job_id)
                return settle_and_return("dry_run", f"Indeed Apply verified ({btn_text})", active)

            signals_before = _confirmation_signals(page)
            before_pages = list(page.context.pages)
            check_stop()
            on_submit()
            clicked_apply = True
            safe_click(btn)
            human_delay(2.0, 3.5)

            # Detect if Indeed opened SmartApply or an external ATS in a new tab.
            new_pages = [p for p in page.context.pages if p not in before_pages]
            if not new_pages:
                page.wait_for_timeout(150)
                new_pages = [p for p in page.context.pages if p not in before_pages]
            if new_pages:
                popup_page = new_pages[-1]
                try:
                    if not popup_page.url or popup_page.url == "about:blank":
                        popup_page.wait_for_url(lambda u: bool(u) and u != "about:blank", timeout=5_000)
                    popup_page.wait_for_load_state("domcontentloaded", timeout=8_000)
                except Exception:
                    pass
                _attach(popup_page)
                active = popup_page

            if self.is_login_url(active.url):
                cleanup()
                raise SessionExpiredError("Indeed asked you to sign in during SmartApply.")
            if self.is_access_denied(active):
                return settle_and_return("blocked", "Indeed asked for verification during SmartApply", active)
            if not self.is_portal_url(active.url):
                return settle_and_return("skipped_external", f"Redirected to external URL: {active.url}", active)

            if is_confirmed_applied(active):
                return settle_and_return("applied", "Indeed Apply confirmed", active)

            container = _wizard_container(active)
            if container is None:
                return settle_and_return("unconfirmed", "Clicked Apply but SmartApply wizard did not open", active)

            last_step_sig: tuple[str, str, str, tuple[str, ...]] | None = None
            answered_total = 0
            submitted_final = False

            for _step in range(12):
                check_stop()
                if self.is_login_url(active.url):
                    cleanup()
                    raise SessionExpiredError("Indeed asked you to sign in during SmartApply.")
                if self.is_access_denied(active):
                    return settle_and_return("blocked", "Indeed asked for verification during SmartApply", active)
                if not self.is_portal_url(active.url):
                    return settle_and_return("skipped_external", f"Redirected to external URL: {active.url}", active)
                if is_confirmed_applied(active):
                    return settle_and_return("applied", f"Submitted via Indeed SmartApply ({answered_total} question(s))", active)

                container = _wizard_container(active)
                if container is None:
                    break

                abort_status, abort_reason, prompts = self._answer_wizard_questions(container, solver)
                if abort_status is not None:
                    return settle_and_return(abort_status, abort_reason, active)
                answered_total += len(prompts)

                action_btn, action_label, is_final = _find_wizard_action_button(container)
                if action_btn is None:
                    break

                step_sig = (active.url, _wizard_heading(container), action_label.lower(), prompts)
                if step_sig == last_step_sig:
                    logger.warning("Indeed SmartApply stuck on repeated step for %s: %s", job.job_id, step_sig[:3])
                    break
                last_step_sig = step_sig

                if is_final:
                    submitted_final = True
                human_delay(1.0, 2.0)
                safe_click(action_btn)
                human_delay(2.0, 3.5)

                if is_confirmed_applied(active):
                    return settle_and_return("applied", f"Submitted via Indeed SmartApply ({answered_total} question(s))", active)

            for _ in range(3):
                if is_confirmed_applied(active):
                    return settle_and_return("applied", f"Submitted via Indeed SmartApply ({answered_total} question(s))", active)
                human_delay(1.0, 1.5)

            if submitted_final:
                return settle_and_return("unconfirmed", "Clicked final Submit on Indeed SmartApply but saw no confirmation", active)
            return settle_and_return("unconfirmed", "Did not reach final Indeed SmartApply confirmation", active)
        except (SessionExpiredError, SiteBlockedError):
            cleanup()
            raise
        except (Exception, RunStopped) as exc:
            if not clicked_apply:
                cleanup()
                raise
            if isinstance(exc, RunStopped):
                for _ in range(5):
                    if is_confirmed_applied(active):
                        return settle_and_return("applied", "Applied just before you pressed Stop", active)
                    active.wait_for_timeout(250)
                return settle_and_return("unconfirmed", "Stopped before Indeed confirmed it", active)
            logger.warning("Error after clicking Apply on Indeed job %s: %s", job.job_id, exc)
            return settle_and_return("unconfirmed", f"Error after clicking Apply: {str(exc)[:150]}", active)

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
