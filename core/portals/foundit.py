"""Foundit.in (formerly Monster India) adapter implementing the JobPortal protocol."""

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
    close_container_safely,
    extract_question_from_container,
    fill_question_answer,
    is_page_closed_error,
    safe_click,
    wait_visible,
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

FOUNDIT_LOGIN_URL = "https://www.foundit.in/rio/login"
FOUNDIT_PROFILE_URL = "https://www.foundit.in/seeker/profile"
FOUNDIT_FRESHNESS_BUCKETS = (1, 3, 7, 15, 30)
SAVE_TIMEOUT_MS = 8_000

FOUNDIT_CAPABILITIES = PortalCapabilities(
    id="foundit",
    display_name="Foundit",
    login_url=FOUNDIT_LOGIN_URL,
    allowed_hosts=("foundit.in",),
    discovery_mode="search",
    login_mode="plain_browser",
    supports_profile_refresh=True,
    default_daily_cap=25,
    default_delay_range=(15.0, 30.0),
    implemented=True,
)

# Sections listing other jobs whose "Applied" labels do not belong to the active job.
_OTHER_JOBS = (
    "aside *, [class*='similar' i] *, [class*='recommend' i] *, [class*='related' i] *, "
    "[class*='other-job' i] *, [role='dialog'] *"
)
_CARD_SELECTOR = "div.srpResultCardContainer, div.cardContainer, article[data-job-id], div[data-job-id]"
_FIRST_TITLE_SELECTOR = (
    "div.srpResultCardContainer .jobTitle a, div.cardContainer .jobTitle a, "
    "article[data-job-id] a[href*='/job/'], div[data-job-id] a[href*='/job/'], a.jobTitle"
)
_PROMPT_SELECTOR = ".question-title, .question, .quesText, legend, p.prompt, h3.question, h4.question, .botMsg .msg, p.msg"
_CLOSE_SELECTORS = (
    "button[aria-label='Close']",
    "button.close",
    ".close-modal",
    ".modalClose",
    "button:has-text('Cancel')",
    "button:has-text('Close')",
)

_SUCCESS_TEXT = re.compile(
    r"^\s*(?:(?:you have |you've )?(?:successfully applied|applied successfully)"
    r"|(?:your )?application (?:has been |was )?(?:successfully )?(?:submitted|sent))\b[^?]*$",
    re.IGNORECASE,
)
_APPLIED_LABEL = re.compile(r"^\s*applied\s*$", re.IGNORECASE)
_POSTED_FALLBACK_RE = re.compile(
    r"\b(?:just now|today|yesterday|few (?:sec|min|hour|hr)s? ago|\d+\s*\+?\s*(?:min|hr|hour|day|week|month)s?\s*ago)\b",
    re.IGNORECASE,
)
_BLOCK_TITLE_RE = re.compile(r"access denied|just a moment|attention required|verify you are human|captcha", re.IGNORECASE)


def _freshness_bucket(days: int) -> int:
    """Map an arbitrary day count onto the smallest Foundit freshness filter that covers it."""
    wanted = max(1, int(days))
    for bucket in FOUNDIT_FRESHNESS_BUCKETS:
        if wanted <= bucket:
            return bucket
    return FOUNDIT_FRESHNESS_BUCKETS[-1]


def build_search_url(
    query: str,
    location: str = "",
    *,
    experience: int = 0,
    freshness_days: int = 2,
) -> str:
    """Construct a Foundit job search URL for one query and optional city."""
    params = [f"query={quote_plus(query.strip())}"]
    if location.strip():
        params.append(f"locations={quote_plus(location.strip())}")
    exp = max(0, int(experience))
    params.append(f"experienceRanges={exp}~{exp}")
    params.append(f"jobFreshness={_freshness_bucket(freshness_days)}")
    return f"https://www.foundit.in/srp/results?{'&'.join(params)}"


def extract_job_id_from_url(url: str) -> str:
    """Extract Foundit numeric job ID from a job detail URL."""
    if not url:
        return ""
    parts = urlsplit(url)
    query_params = {k.lower(): v[0] for k, v in parse_qs(parts.query).items() if v}
    for key in ("jobid", "id"):
        if query_params.get(key) and query_params[key].isdigit():
            return query_params[key]
    match = re.search(r"-(\d{5,})(?:\?|$|/)", parts.path)
    if match:
        return match.group(1)
    digits = re.search(r"(\d{6,})", parts.path)
    return digits.group(1) if digits else ""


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
    """Return True when a Foundit POST/PUT apply API call succeeded."""
    if method.upper() not in ("POST", "PUT") or status not in (200, 201):
        return False
    if not host_matches(url, FOUNDIT_CAPABILITIES.allowed_hosts):
        return False
    path = (urlsplit(url or "").path or "").lower()
    if any(
        bad in path
        for bad in ("validate", "draft", "question", "save-progress", "bookmark", "view", "analytics", "log", "start", "init", "status", "preview")
    ):
        return False
    return any(token in path for token in ("/apply", "/jobapply", "/quickapply", "/saveapply"))


def _has_challenge_widget(page: Page) -> bool:
    try:
        challenge = page.locator(
            "iframe[src*='turnstile' i], iframe[src*='recaptcha' i], iframe[src*='hcaptcha' i], #cf-challenge-running"
        )
        return challenge.locator("visible=true").count() > 0
    except Exception:
        return False


def _extract_key_skills(page: Page) -> list[str]:
    try:
        texts = page.locator(
            "[class*='skill'] a, [class*='skillChip'], .skill-tag, .job-skills li"
        ).all_inner_texts()
    except Exception as exc:
        logger.debug("Could not read Foundit key skills: %s", exc)
        return []
    return list(dict.fromkeys(text.strip() for text in texts if text.strip() and len(text.strip()) <= 60))


def _extract_description(page: Page) -> str:
    selectors = (
        "#jobDescription",
        ".jobDescription",
        "[class*='jobDescription']",
        "[class*='job-desc']",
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
    """Extract key skills (on the first line, when shown) and description from a Foundit job page."""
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
            f":is(#already-applied, .already-applied, [class*='apply-success' i], [class*='appliedSuccess' i]):not({_OTHER_JOBS})"
        ),
    }
    found: set[str] = set()
    for name, locator in candidates.items():
        try:
            if locator.locator("visible=true").count() > 0:
                found.add(name)
        except Exception as exc:
            logger.debug("Could not check Foundit confirmation signal '%s': %s", name, exc)
    return found


def _find_apply_button(page: Page) -> tuple[Locator | None, str]:
    """Locate the primary Apply / Quick Apply / Company Site / Already Applied button."""
    primary = page.locator(
        f":is(button#applyNowBtn, button.applyNowBtn, button[data-testid='apply-button'], "
        f"button.apply-btn, button[class*='applyNow' i]):not({_OTHER_JOBS})"
    ).first
    try:
        primary.wait_for(state="visible", timeout=2_000)
        return primary, (primary.inner_text() or "").strip()
    except Exception as exc:
        logger.debug("No primary Foundit apply button, trying other layouts: %s", exc)

    selectors = (
        f"button:not({_OTHER_JOBS}):has-text('Apply on company site')",
        f"a:not({_OTHER_JOBS}):has-text('Apply on company site')",
        f"button:not({_OTHER_JOBS}):has-text('Quick Apply')",
        f"button:not({_OTHER_JOBS}):has-text('Apply Now')",
        f"button:not({_OTHER_JOBS}):has-text('Apply')",
    )
    for selector in selectors:
        loc = page.locator(selector).first
        try:
            if wait_visible(loc, timeout=1_500):
                return loc, (loc.inner_text() or "").strip()
        except Exception:
            continue

    already_applied = page.locator(
        f":is(span, button, #already-applied):not({_OTHER_JOBS})"
    ).filter(has_text=_APPLIED_LABEL).first
    try:
        if wait_visible(already_applied, timeout=1_500):
            txt = (already_applied.inner_text() or "").strip()
            if _APPLIED_LABEL.match(txt):
                return already_applied, txt
    except Exception:
        pass

    return None, ""


def _find_questionnaire_modal(page: Page) -> Locator | None:
    """Return an active Foundit screening modal, ignoring unrelated cookie or promo dialogs."""
    specific = page.locator(
        "[class*='applyModal' i], [class*='questionnaire' i], .apply-questionnaire-modal"
    ).first
    try:
        if specific.is_visible(timeout=3_000):
            return specific
    except Exception:
        pass
    dialog = page.locator("div[role='dialog']:visible").first
    try:
        if dialog.count() > 0 and dialog.is_visible(timeout=500):
            if dialog.locator(f"input, textarea, select, {_PROMPT_SELECTOR}").count() > 0:
                return dialog
    except Exception:
        pass
    return None


class FounditPortal:
    """JobPortal adapter for Foundit.in."""

    capabilities: PortalCapabilities = FOUNDIT_CAPABILITIES

    def is_portal_url(self, url: str) -> bool:
        return host_matches(url, self.capabilities.allowed_hosts)

    def is_login_url(self, url: str) -> bool:
        path = (urlsplit(url or "").path or "").lower().rstrip("/")
        return (
            "/rio/login" in path
            or "/login" in path
            or "/signin" in path
            or path.endswith("/register")
        )

    def is_access_denied(self, page: Page, status: int | None = None) -> bool:
        if status in (403, 429):
            return True
        if _BLOCK_TITLE_RE.search(page.title() or ""):
            return True
        return _has_challenge_widget(page)

    def verify_session(self, page: Page) -> bool:
        """Open the Foundit seeker profile page and verify the user stays logged in."""
        logger.info("Verifying Foundit session at %s", FOUNDIT_PROFILE_URL)
        response = page.goto(FOUNDIT_PROFILE_URL, wait_until="domcontentloaded")
        try:
            page.wait_for_load_state("networkidle", timeout=10_000)
        except Exception:
            logger.debug("Foundit profile page kept loading; checking URL anyway.")

        if self.is_access_denied(page, response.status if response else None):
            raise SiteBlockedError("Foundit refused access or asked for verification. Wait before trying again.")

        path = (urlsplit(page.url).path or "").lower()
        if not self.is_portal_url(page.url) or self.is_login_url(page.url):
            logger.warning("Not logged in to Foundit.")
            return False
        if "/seeker/" not in path and "/profile" not in path:
            logger.warning("Foundit redirected away from profile (%s).", page.url)
            return False
        logger.info("Foundit session verified.")
        return True

    def refresh_profile(self, page: Page, *, dry_run: bool = False) -> bool:
        """Re-save the Foundit resume headline to refresh recruiter visibility."""
        logger.info("Navigating to Foundit profile for refresh: %s", FOUNDIT_PROFILE_URL)
        page.goto(FOUNDIT_PROFILE_URL, wait_until="domcontentloaded")
        human_delay(2.0, 3.5)

        if self.is_login_url(page.url):
            logger.error("Foundit session expired during profile refresh (%s)", page.url)
            return False

        edit_selectors = (
            "[class*='resumeHeadline' i] button, [class*='resumeHeadline' i] .edit",
            "[class*='profileHeadline' i] button, [class*='profileHeadline' i] .edit",
            "button[aria-label*='headline' i]",
            "#resumeHeadline .edit",
        )
        edit_btn = None
        for sel in edit_selectors:
            loc = page.locator(sel).first
            try:
                if loc.is_visible(timeout=2_000):
                    edit_btn = loc
                    break
            except Exception:
                continue

        if edit_btn is None:
            logger.warning("Could not locate Foundit resume headline edit button; skipping refresh.")
            return False

        if dry_run:
            logger.info("[DRY-RUN] Found Foundit headline edit button; skipping save click.")
            return True

        try:
            edit_btn.click()
            human_delay(1.2, 2.0)

            textarea = page.locator(
                "textarea[name*='headline' i], [class*='headline' i] textarea, div[role='dialog'] textarea"
            ).first
            textarea.wait_for(state="visible", timeout=8_000)

            current = textarea.input_value().strip()
            if not current:
                logger.warning("Foundit headline textarea was empty; aborting refresh without saving.")
                return False

            updated = current[:-1] if current.endswith(".") else f"{current}."
            textarea.fill(updated)
            human_delay(1.0, 1.8)

            save_btn = page.locator(
                "div[role='dialog'] button:has-text('Save'), [class*='headline' i] button:has-text('Save'), button[type='submit']:visible"
            ).first
            save_btn.click()
            human_delay(1.5, 2.5)

            try:
                textarea.wait_for(state="hidden", timeout=SAVE_TIMEOUT_MS)
            except PlaywrightTimeoutError:
                logger.warning("Foundit did not confirm that the headline was saved.")
                return False
            logger.info("Foundit resume headline refreshed successfully.")
            return True
        except Exception as exc:
            logger.warning("Foundit profile refresh failed non-fatally: %s", exc)
            return False

    def _go_to_next_page(self, page: Page) -> bool:
        next_btn = page.locator(
            "button:has-text('Next'), a:has-text('Next'), button[aria-label*='Next' i], a[aria-label*='Next' i]"
        ).last
        if next_btn.count() == 0 or _is_disabled_control(next_btn):
            return False
        try:
            before = page.locator(_FIRST_TITLE_SELECTOR).first.get_attribute("href")
            next_btn.click(timeout=5_000)
            page.wait_for_function(
                "([selector, before]) => { const a = document.querySelector(selector); return a && a.getAttribute('href') !== before; }",
                arg=[_FIRST_TITLE_SELECTOR, before],
                timeout=10_000,
            )
        except PlaywrightTimeoutError:
            return False
        human_delay(2.5, 4.5)
        return True

    def _scrape_cards_on_page(self, page: Page, query: str, max_age_hours: float | None = None) -> list[JobListing]:
        card_selectors = (
            "div.srpResultCardContainer",
            "div.cardContainer",
            "article[data-job-id]",
            "div[data-job-id]",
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
        unreadable_dates = 0
        for idx in range(count):
            card = cards.nth(idx)
            try:
                raw_id = (card.get_attribute("data-job-id") or card.get_attribute("id") or "").strip()
                title_link = card.locator(".jobTitle a, a.jobTitle, h3 a[href*='/job/'], a[href*='/job/']").first
                if title_link.count() == 0:
                    continue

                title = (title_link.inner_text() or "").strip()
                href = (title_link.get_attribute("href") or "").strip()
                if not href:
                    continue
                if href.startswith("/"):
                    href = f"https://www.foundit.in{href}"

                if not raw_id or not raw_id.isdigit():
                    raw_id = extract_job_id_from_url(href) or raw_id
                if not raw_id:
                    continue

                company_el = card.locator(".companyName a, .companyName, [class*='companyName']").first
                company = (company_el.inner_text() if company_el.count() > 0 else "").strip() or "Unknown"

                loc_el = card.locator(".details.location, [class*='location'], .loc").first
                location = (loc_el.inner_text() if loc_el.count() > 0 else "").strip()

                exp_el = card.locator(".experience, [class*='experience']").first
                experience = (exp_el.inner_text() if exp_el.count() > 0 else "").strip()

                if max_age_hours is not None:
                    post_el = card.locator(".postedOn, [class*='posted'], .timeText").first
                    posted_text = (post_el.inner_text() if post_el.count() > 0 else "").strip()
                    if not posted_text:
                        fallback = _POSTED_FALLBACK_RE.search((card.inner_text() or "").strip())
                        posted_text = fallback.group(0) if fallback else ""
                    posted_hours = parse_posted_age_hours(posted_text)
                    if posted_hours is None:
                        unreadable_dates += 1
                        logger.warning("Skipping Foundit '%s': could not read posted date ('%s').", title, posted_text)
                        continue
                    if posted_hours > max_age_hours:
                        continue

                skills = [text.strip() for text in card.locator(".skillTitle, .skills a, .skill-tag, [class*='skill'] span").all_inner_texts()]
                summary_el = card.locator(".jobDesc, [class*='jobDesc'], .description").first
                summary = (summary_el.inner_text() if summary_el.count() > 0 else "").strip()

                listings.append(
                    JobListing(
                        job_id=make_job_id("foundit", raw_id),
                        title=title,
                        company=company,
                        location=location,
                        experience=experience,
                        url=href,
                        query=query,
                        skills=tuple(dict.fromkeys(skill for skill in skills if skill)),
                        summary=summary[:500],
                        platform="foundit",
                        external_job_id=raw_id,
                    )
                )
            except Exception as exc:
                logger.debug("Failed to parse Foundit card #%d: %s", idx, exc)
                continue

        if count >= 3 and unreadable_dates >= count * 0.8:
            logger.warning(
                "Could not read posted dates on %d of %d Foundit cards for '%s'; the page layout may have changed.",
                unreadable_dates,
                count,
                query,
            )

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
                logger.info("Searching Foundit [%s | %s | page %d]", query, city or "any city", page_num)
                response = None
                if page_num == 1:
                    url = build_search_url(
                        query,
                        city,
                        experience=search_cfg.experience_years,
                        freshness_days=search_cfg.freshness_days,
                    )
                    response = page.goto(url, wait_until="domcontentloaded")
                    human_delay(2.5, 4.5)
                elif not self._go_to_next_page(page):
                    logger.info("No more Foundit result pages for '%s'.", query)
                    break

                if self.is_login_url(page.url):
                    raise SessionExpiredError("Foundit logged you out during the search. Log in again.")
                if self.is_access_denied(page, response.status if response else None):
                    raise SiteBlockedError("Foundit refused the search or asked for verification. Wait before trying again.")

                try:
                    page.locator(_CARD_SELECTOR).first.wait_for(state="visible", timeout=8_000)
                except Exception:
                    logger.info("No Foundit job cards rendered for '%s' page %d; stopping pagination.", query, page_num)
                    break

                page_listings = self._scrape_cards_on_page(page, query, max_age_hours=max_age_hours)
                if not page_listings:
                    continue

                for item in page_listings:
                    if item.job_id not in seen_ids:
                        seen_ids.add(item.job_id)
                        collected.append(item)

        return collected

    def _open_job(self, page: Page, job: JobListing) -> tuple[ApplyOutcome | None, Locator | None, str]:
        logger.info("Opening Foundit job %s: %s @ %s", job.job_id, job.title, job.company)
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
                return ApplyOutcome("failed", f"Navigation aborted and landed off-Foundit: {page.url}"), None, ""
        human_delay(2.0, 3.5)

        if not self.is_portal_url(page.url):
            return ApplyOutcome("skipped_external", f"Redirected to external URL: {page.url}"), None, ""
        if self.is_login_url(page.url):
            raise SessionExpiredError("Foundit logged you out. Log in again to continue.")
        if self.is_access_denied(page, status_code):
            logger.warning("Foundit refused access to job %s.", job.job_id)
            return ApplyOutcome("blocked", "Foundit refused access or asked for verification"), None, ""

        btn, btn_text = _find_apply_button(page)
        if btn is None:
            if _confirmation_signals(page):
                return ApplyOutcome("already_applied_on_site", "Already applied"), None, ""
            return ApplyOutcome("failed", "Apply button not found"), None, ""

        if re.search(r"\b(login|log in|register|sign in)\b", btn_text, re.IGNORECASE):
            raise SessionExpiredError("Foundit is asking you to log in before applying.")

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
            if is_page_closed_error(exc):
                raise
            logger.warning("Unhandled exception on Foundit job %s (%s @ %s): %s", job.job_id, job.title, job.company, exc)
            return ApplyOutcome(status="failed", reason=str(exc)[:200])

    def check_job(self, page: Page, job: JobListing) -> ApplyOutcome:
        """Open a Foundit job without clicking Apply and extract its description."""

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
                logger.info("[DRY-RUN] Verified Foundit Apply button ('%s') for %s; not clicking submit.", btn_text, job.job_id)
                return settle_and_return("dry_run", f"Direct Apply verified ({btn_text})")

            signals_before = _confirmation_signals(page)
            check_stop()
            on_submit()
            clicked_apply = True
            safe_click(btn)
            human_delay(2.0, 3.5)

            if not self.is_portal_url(page.url):
                return settle_and_return("skipped_external", f"Redirected to external URL: {page.url}")

            if is_confirmed_applied():
                return settle_and_return("applied", "Quick apply succeeded")

            modal = _find_questionnaire_modal(page)
            if modal is None:
                if is_confirmed_applied():
                    return settle_and_return("applied", "Quick apply succeeded")
                return settle_and_return("unconfirmed", "Clicked Apply but saw no confirmation")

            last_question_sig: tuple[str, str, tuple[str, ...]] | None = None
            for step in range(15):
                if is_confirmed_applied():
                    return settle_and_return("applied", f"Submitted after {step} question(s)")

                question, target = extract_question_from_container(
                    modal,
                    _PROMPT_SELECTOR,
                    disallowed_prompts=DEFAULT_DISALLOWED_PROMPTS,
                )
                if question is None or target is None:
                    submit_btn = modal.locator(
                        "button:has-text('Submit'), button:has-text('Apply'), button:has-text('Save'), button:has-text('Continue')"
                    ).first
                    if submit_btn.count() > 0 and submit_btn.is_visible(timeout=1_000):
                        safe_click(submit_btn)
                        human_delay(2.0, 3.5)
                    for _ in range(3):
                        if is_confirmed_applied():
                            return settle_and_return("applied", f"Submitted after {step} question(s)")
                        human_delay(1.0, 1.5)
                    break

                question_sig = (question.prompt, question.input_type, tuple(question.options))
                if question_sig == last_question_sig:
                    logger.warning("Foundit questionnaire stuck on repeated prompt for %s: '%s'", job.job_id, question.prompt)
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
                    "button:has-text('Next'), button:has-text('Continue'), button:has-text('Submit'), button:has-text('Apply'), button:has-text('Save')"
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
                    return settle_and_return("applied", "Questionnaire completed")
                human_delay(1.0, 1.5)

            close_container_safely(page, modal, _CLOSE_SELECTORS)
            return settle_and_return("unconfirmed", "Answered the questionnaire but saw no confirmation")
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
                return settle_and_return("unconfirmed", "Stopped before Foundit confirmed it")
            logger.warning("Error after clicking Apply on Foundit job %s: %s", job.job_id, exc)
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
