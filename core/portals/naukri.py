"""Naukri.com adapter implementing the JobPortal protocol."""

from __future__ import annotations

from typing import Callable

from playwright.sync_api import Page

import config
from core import applier, browser, job_scraper, profile_refresher
from core.portals.base import ApplyOutcome, JobListing, PortalCapabilities, SearchConfig
from core.questionnaire import QuestionnaireSolver

NAUKRI_CAPABILITIES = PortalCapabilities(
    id="naukri",
    display_name="Naukri",
    login_url=config.NAUKRI_LOGIN_URL,
    allowed_hosts=("naukri.com",),
    discovery_mode="search",
    login_mode="playwright",
    supports_profile_refresh=True,
    default_daily_cap=35,
    default_delay_range=(15.0, 30.0),
    implemented=True,
)


class NaukriPortal:
    """Adapter wrapping Naukri's session, search, profile refresh, and apply flows."""

    capabilities: PortalCapabilities = NAUKRI_CAPABILITIES

    def is_portal_url(self, url: str) -> bool:
        return browser.is_naukri_url(url)

    def is_login_url(self, url: str) -> bool:
        return browser.is_login_page_url(url)

    def is_access_denied(self, page: Page, status: int | None = None) -> bool:
        return browser.is_access_denied(page, status)

    def verify_session(self, page: Page) -> bool:
        return browser.verify_session(page)

    def refresh_profile(self, page: Page, *, dry_run: bool = False) -> bool:
        return profile_refresher.refresh_profile(page, dry_run=dry_run)

    def collect_jobs(
        self,
        page: Page,
        search_cfg: SearchConfig,
        *,
        should_stop: Callable[[], bool] = lambda: False,
    ) -> list[JobListing]:
        return job_scraper.collect_jobs(
            page,
            queries=list(search_cfg.queries),
            locations=list(search_cfg.locations),
            max_pages_per_query=search_cfg.max_pages_per_query,
            should_stop=should_stop,
        )

    def check_job(self, page: Page, job: JobListing) -> ApplyOutcome:
        return applier.check_job(page, job)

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
        return applier.safe_apply_to_job(
            page,
            job,
            solver,
            dry_run=dry_run,
            match_score=match_score,
            on_submit=on_submit,
        )
