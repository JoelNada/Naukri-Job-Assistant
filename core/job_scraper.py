"""Naukri job search scraper with pagination and Direct Apply filtering."""

from __future__ import annotations

import logging
import re
from typing import Callable

from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

import config
from core.browser import SessionExpiredError, SiteBlockedError, human_delay, is_access_denied, is_login_page_url
from core.portals.base import JobListing

logger = logging.getLogger(__name__)

EXTERNAL_APPLY_PHRASES = (
    "apply on company site",
    "company site",
    "apply on employer site",
)

_POSTED_FALLBACK_RE = re.compile(
    r"\b(?:just now|today|yesterday|few (?:sec|min|hour|hr)s? ago|\d+\s*\+?\s*(?:min|hr|hour|day|week|month)s?\s*ago)\b",
    re.IGNORECASE,
)


def _slugify(text: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", text.strip().lower()).strip("-")
    return slug or "jobs"


def extract_job_id_from_url(url: str) -> str:
    """Extract Naukri numeric job ID from a job detail URL."""
    if not url:
        return ""
    match = re.search(r"-(\d{6,})(?:\?|$|/)", url)
    if match:
        return match.group(1)
    digits = re.search(r"(\d{8,})", url)
    return digits.group(1) if digits else ""


def is_external_apply_label(button_text: str) -> bool:
    """Return True if a button label indicates an external company-site application."""
    normalized = re.sub(r"\s+", " ", (button_text or "").strip().lower())
    return any(phrase in normalized for phrase in EXTERNAL_APPLY_PHRASES)


def build_search_url(
    query: str,
    location: str = "",
    *,
    experience: int | None = None,
    freshness_days: int | None = None,
) -> str:
    """Construct a Naukri job search URL for one query in one city (or anywhere)."""
    # Read at call time so settings changed in the GUI apply without a restart.
    experience = config.EXPERIENCE_YEARS if experience is None else experience
    freshness_days = config.FRESHNESS_DAYS if freshness_days is None else freshness_days
    query_slug = _slugify(query)
    base_path = f"https://www.naukri.com/{query_slug}-jobs"
    if location:
        base_path += f"-in-{_slugify(location)}"

    # Do not add k= or l=: with them present Naukri ignores both experience and jobAge.
    return f"{base_path}?experience={experience}&jobAge={freshness_days}"


CARD_SELECTOR = "div.srp-jobtuple-wrapper, article.jobTuple, [data-job-id]"
FIRST_TITLE_SELECTOR = ".srp-jobtuple-wrapper a.title, .jobTuple a.title, [data-job-id] a.title"


def _is_disabled_link(locator) -> bool:
    """Return True when a pagination link is visibly disabled."""
    try:
        if locator.get_attribute("disabled") is not None:
            return True
        if (locator.get_attribute("aria-disabled") or "").strip().lower() == "true":
            return True
        classes = (locator.get_attribute("class") or "").lower()
        return "disabled" in classes
    except Exception:
        return False


def _go_to_next_page(page: Page) -> bool:
    """Click Naukri's own Next link. Opening a '-2' address directly can show page 1 again."""
    next_link = page.locator("a:has-text('Next')").last
    if next_link.count() == 0 or _is_disabled_link(next_link):
        return False
    try:
        before = page.locator(FIRST_TITLE_SELECTOR).first.get_attribute("href")
        next_link.click(timeout=5_000)
        page.wait_for_function(
            "([selector, before]) => { const a = document.querySelector(selector); return a && a.getAttribute('href') !== before; }",
            arg=[FIRST_TITLE_SELECTOR, before],
            timeout=10_000,
        )
    except PlaywrightTimeoutError:
        return False
    human_delay(2.5, 4.5)
    return True


def parse_posted_age_hours(text: str) -> float | None:
    """Return the oldest a job can be, in hours, given Naukri's posted label (None if unreadable).

    Naukri rounds down to whole days, so '1 Day Ago' can mean anything up to 48 hours.
    Labels for the current day carry no exact hour and count as fresh.
    """
    low = (text or "").strip().lower()
    if re.search(r"just now|today|few (sec|min|hour|hr)", low):
        return 0.0
    if "yesterday" in low:
        return 48.0
    m = re.search(r"(\d+)\s*\+?\s*(min|hr|hour|day|week|month)", low)
    if not m:
        return None
    value, unit = float(m.group(1)), m.group(2)
    if unit == "min":
        return value / 60.0
    if unit in ("hr", "hour"):
        return value
    return (value + 1) * {"day": 24.0, "week": 168.0, "month": 720.0}[unit]


def _scrape_cards_on_page(page: Page, query: str, max_age_hours: float | None = None) -> list[JobListing]:
    """Extract job listings from the currently loaded Naukri search results page."""
    card_selectors = [
        "div.srp-jobtuple-wrapper",
        "article.jobTuple",
        "[data-job-id]",
    ]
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
            job_id = (card.get_attribute("data-job-id") or "").strip()

            title_link = card.locator("a.title, a[title][href*='job-listings']").first
            if title_link.count() == 0:
                continue

            title = (title_link.inner_text() or "").strip()
            href = (title_link.get_attribute("href") or "").strip()
            if not href:
                continue
            if href.startswith("/"):
                href = f"https://www.naukri.com{href}"

            if not job_id:
                job_id = extract_job_id_from_url(href)
            if not job_id:
                continue

            company_el = card.locator("a.comp-name, .comp-dtls-wrap a.subTitle").first
            company = (company_el.inner_text() if company_el.count() > 0 else "").strip() or "Unknown"

            loc_el = card.locator(".locWdth, .loc-wrap span, span.locWdth").first
            location = (loc_el.inner_text() if loc_el.count() > 0 else "").strip()

            exp_el = card.locator(".expwdth, .exp-wrap span, span.expwdth").first
            experience = (exp_el.inner_text() if exp_el.count() > 0 else "").strip()

            if max_age_hours is not None:
                post_el = card.locator("span.job-post-day, .job-post-day, span[class*='post-day']").first
                posted_text = (post_el.inner_text() if post_el.count() > 0 else "").strip()
                if not posted_text:
                    card_text = (card.inner_text() or "").strip()
                    fallback = _POSTED_FALLBACK_RE.search(card_text)
                    posted_text = fallback.group(0) if fallback else ""
                posted_hours = parse_posted_age_hours(posted_text)
                if posted_hours is None:
                    unreadable_dates += 1
                    logger.warning("Skipping '%s': could not read when it was posted ('%s').", title, posted_text)
                    continue
                if posted_hours > max_age_hours:
                    logger.debug("Skipping '%s' (%s > %.1fh limit).", title, posted_text, max_age_hours)
                    continue

            skills = [text.strip() for text in card.locator("ul.tags-gt li, .tag-li").all_inner_texts()]
            summary_el = card.locator(".job-desc").first
            summary = (summary_el.inner_text() if summary_el.count() > 0 else "").strip()

            listings.append(
                JobListing(
                    job_id=job_id,
                    title=title,
                    company=company,
                    location=location,
                    experience=experience,
                    url=href,
                    query=query,
                    skills=tuple(dict.fromkeys(skill for skill in skills if skill)),
                    summary=summary[:500],
                )
            )
        except Exception as exc:
            logger.debug("Failed to parse job card #%d: %s", idx, exc)
            continue

    if count >= 3 and unreadable_dates >= count * 0.8:
        logger.warning(
            "Could not read posted dates on %d of %d Naukri cards for '%s'; the page layout may have changed.",
            unreadable_dates,
            count,
            query,
        )

    return listings


def collect_jobs(
    page: Page,
    queries: list[str] | None = None,
    locations: list[str] | None = None,
    *,
    max_pages_per_query: int | None = None,
    should_stop: Callable[[], bool] = lambda: False,
) -> list[JobListing]:
    """Iterate configured search queries and paginate to collect unique job listings."""
    search_queries = queries or config.SEARCH_QUERIES
    max_pages_per_query = config.MAX_PAGES_PER_QUERY if max_pages_per_query is None else max_pages_per_query
    target_locations = config.TARGET_LOCATIONS if locations is None else locations

    seen_ids: set[str] = set()
    collected: list[JobListing] = []

    max_age_hours = float(config.FRESHNESS_VALUE) * (1 if config.FRESHNESS_UNIT == "hours" else 24)
    # One city at a time: with several in one address, Naukri drops the experience and age filters.
    searches = [(query, city) for query in search_queries for city in target_locations or [""]]
    for query, city in searches:
        for page_num in range(1, max_pages_per_query + 1):
            if should_stop():
                return collected
            logger.info("Searching Naukri [%s | %s | page %d]", query, city or "any city", page_num)
            response = None
            if page_num == 1:
                response = page.goto(build_search_url(query, city), wait_until="domcontentloaded")
                human_delay(2.5, 4.5)
            elif not _go_to_next_page(page):
                logger.info("No more result pages for '%s'.", query)
                break

            if is_login_page_url(page.url):
                raise SessionExpiredError("Naukri logged you out during the search. Log in again.")
            if is_access_denied(page, response.status if response else None):
                raise SiteBlockedError("Naukri refused the search. The run was stopped; wait before trying again.")

            # Wait briefly for job cards to render client-side
            try:
                page.locator(CARD_SELECTOR).first.wait_for(state="visible", timeout=8_000)
            except Exception:
                logger.info("No job cards rendered for '%s' page %d; stopping pagination for query.", query, page_num)
                break

            page_listings = _scrape_cards_on_page(page, query, max_age_hours=max_age_hours)
            if not page_listings:
                # Results are not sorted by date, so later pages can still hold fresh jobs.
                logger.info("No fresh jobs for '%s' on page %d; checking the next page.", query, page_num)
                continue

            added = 0
            for item in page_listings:
                if item.job_id not in seen_ids:
                    seen_ids.add(item.job_id)
                    collected.append(item)
                    added += 1

            logger.info("Collected %d new jobs (%d total unique) from '%s' page %d.", added, len(collected), query, page_num)

    return collected
