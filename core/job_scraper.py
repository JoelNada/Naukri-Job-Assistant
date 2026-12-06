"""Naukri job search scraper with pagination and Direct Apply filtering."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from urllib.parse import quote_plus

from playwright.sync_api import Page

import config
from core.browser import human_delay, is_login_page_url

logger = logging.getLogger(__name__)

EXTERNAL_APPLY_PHRASES = (
    "apply on company site",
    "company site",
    "apply on employer site",
)


@dataclass(frozen=True)
class JobListing:
    """Metadata for a scraped Naukri job card."""

    job_id: str
    title: str
    company: str
    location: str
    experience: str
    url: str
    query: str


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
    locations: list[str],
    *,
    experience: int = config.EXPERIENCE_YEARS,
    freshness_days: int = config.FRESHNESS_DAYS,
    page_num: int = 1,
) -> str:
    """Construct a Naukri job search URL for the given query, locations, and page."""
    query_slug = _slugify(query)
    loc_joined = ", ".join(locations) if locations else ""
    if loc_joined:
        loc_slug = "-".join(_slugify(loc) for loc in locations)
        base_path = f"https://www.naukri.com/{query_slug}-jobs-in-{loc_slug}"
    else:
        base_path = f"https://www.naukri.com/{query_slug}-jobs"

    if page_num > 1:
        base_path = f"{base_path}-{page_num}"

    params = [
        f"k={quote_plus(query)}",
        f"experience={experience}",
        f"jobAge={freshness_days}",
    ]
    if loc_joined:
        params.insert(1, f"l={quote_plus(loc_joined)}")

    return f"{base_path}?{'&'.join(params)}"


def parse_posted_age_hours(text: str) -> float | None:
    """Parse Naukri's posted-time label (e.g. '2 hours ago', 'Just now') into hours."""
    if not text:
        return None
    low = text.strip().lower()
    if any(k in low for k in ("just now", "few second", "today")):
        return 0.0
    m = re.search(r"(\d+)\s*\+?\s*(min|minute|mins|minutes|hr|hrs|hour|hours|day|days)", low)
    if not m:
        return None
    val = float(m.group(1))
    unit = m.group(2)
    if unit.startswith("min"):
        return val / 60.0
    if unit.startswith(("hr", "hour")):
        return val
    if unit.startswith("day"):
        return val * 24.0
    return None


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
                posted_hours = parse_posted_age_hours(posted_text)
                if posted_hours is not None and posted_hours > max_age_hours:
                    logger.debug("Skipping '%s' (%s > %.1fh limit).", title, posted_text, max_age_hours)
                    continue

            listings.append(
                JobListing(
                    job_id=job_id,
                    title=title,
                    company=company,
                    location=location,
                    experience=experience,
                    url=href,
                    query=query,
                )
            )
        except Exception as exc:
            logger.debug("Failed to parse job card #%d: %s", idx, exc)
            continue

    return listings


def collect_jobs(
    page: Page,
    queries: list[str] | None = None,
    locations: list[str] | None = None,
    *,
    max_pages_per_query: int = config.MAX_PAGES_PER_QUERY,
) -> list[JobListing]:
    """Iterate configured search queries and paginate to collect unique job listings."""
    search_queries = queries or config.SEARCH_QUERIES
    target_locations = config.TARGET_LOCATIONS if locations is None else locations

    seen_ids: set[str] = set()
    collected: list[JobListing] = []

    max_age_hours = float(config.FRESHNESS_VALUE) if config.FRESHNESS_UNIT == "hours" else None
    for query in search_queries:
        for page_num in range(1, max_pages_per_query + 1):
            url = build_search_url(query, target_locations, freshness_days=config.FRESHNESS_DAYS, page_num=page_num)
            logger.info("Searching Naukri [%s | page %d]: %s", query, page_num, url)
            page.goto(url, wait_until="domcontentloaded")
            human_delay(2.5, 4.5)

            if is_login_page_url(page.url):
                raise RuntimeError("Session expired during job search (redirected to login).")

            # Wait briefly for job cards to render client-side
            try:
                page.locator("div.srp-jobtuple-wrapper, article.jobTuple, [data-job-id]").first.wait_for(
                    state="visible", timeout=8_000
                )
            except Exception:
                logger.info("No job cards rendered for '%s' page %d; stopping pagination for query.", query, page_num)
                break

            page_listings = _scrape_cards_on_page(page, query, max_age_hours=max_age_hours)
            if not page_listings:
                logger.info("Empty results for '%s' page %d; moving to next query.", query, page_num)
                break

            added = 0
            for item in page_listings:
                if item.job_id not in seen_ids:
                    seen_ids.add(item.job_id)
                    collected.append(item)
                    added += 1

            logger.info("Collected %d new jobs (%d total unique) from '%s' page %d.", added, len(collected), query, page_num)

    return collected
