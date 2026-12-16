"""Tests for the Indeed India (in.indeed.com + smartapply.indeed.com) portal adapter."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import config
from core import runner
from core.browser import SessionExpiredError, SiteBlockedError
from core.portals import indeed
from core.portals.base import ApplyOutcome, JobListing, SearchConfig
from core.portals.indeed import (
    IndeedPortal,
    _is_apply_api_success,
    _is_confirmation_url,
    build_search_url,
    extract_job_id_from_url,
)
from core.portals.registry import get_portal, is_implemented_portal, list_portal_catalog
from core.questionnaire import AiLimitError, ResolutionResult
from core.tracker import JobTracker
from tests.test_browser_flows import BrowserTestCase

JOB_ID = "jk111122223333aa"
JOB = JobListing(
    f"indeed:{JOB_ID}",
    "Senior React Developer",
    "Razorpay",
    "Bengaluru",
    "",
    f"https://in.indeed.com/viewjob?jk={JOB_ID}",
    "React Developer",
    platform="indeed",
    external_job_id=JOB_ID,
)


def apply_btn(label: str = "Apply now", onclick: str = "") -> str:
    return f'<button id="indeedApplyButton" onclick="window.clicks=(window.clicks||0)+1;{onclick}">{label}</button>'


def nav_apply_page(target_url: str, *, popup: bool = False) -> str:
    action = f"window.open('{target_url}', '_blank')" if popup else f"location='{target_url}'"
    return f"<title>Job</title>{apply_btn('Apply now', action)}"


class TestIndeedHelpers(unittest.TestCase):
    def test_build_search_url_and_fromage_buckets(self) -> None:
        self.assertEqual(
            build_search_url("React Developer", "Bengaluru", freshness_days=2),
            "https://in.indeed.com/jobs?q=React+Developer&l=Bengaluru&fromage=3",
        )
        self.assertEqual(
            build_search_url("Python", "", freshness_days=1),
            "https://in.indeed.com/jobs?q=Python&fromage=1",
        )
        self.assertIn("fromage=14", build_search_url("Java", freshness_days=30))

    def test_extract_job_id_from_url_variants(self) -> None:
        self.assertEqual(extract_job_id_from_url(JOB.url), JOB_ID)
        self.assertEqual(extract_job_id_from_url("https://in.indeed.com/jobs?q=react&vjk=jk222233334444bb"), "jk222233334444bb")
        self.assertEqual(extract_job_id_from_url("https://in.indeed.com/viewjob/jk333344445555cc"), "jk333344445555cc")
        self.assertEqual(extract_job_id_from_url("https://in.indeed.com/jobs?q=react"), "")

    def test_apply_api_and_confirmation_url_matchers(self) -> None:
        self.assertTrue(_is_apply_api_success("https://smartapply.indeed.com/beta/api/v1/apply/submit", "POST", 200))
        self.assertTrue(_is_apply_api_success("https://smartapply.indeed.com/submitApplication", "PUT", 201))
        self.assertFalse(_is_apply_api_success("https://smartapply.indeed.com/beta/api/v1/apply/submit", "GET", 200))
        self.assertFalse(_is_apply_api_success("https://smartapply.indeed.com/beta/api/v1/apply/continue", "POST", 200))
        self.assertFalse(_is_apply_api_success("https://smartapply.indeed.com/beta/api/v1/resume/save-progress", "POST", 200))
        self.assertFalse(_is_apply_api_success("https://smartapply.indeed.com/beta/api/v1/apply/submit", "POST", 400))

        self.assertTrue(_is_confirmation_url("https://smartapply.indeed.com/beta/indeedapply/form/post-apply"))
        self.assertFalse(_is_confirmation_url("https://smartapply.indeed.com/beta/indeedapply/form/resume"))
        self.assertFalse(_is_confirmation_url("https://evil.example/post-apply"))

    def test_indeed_is_registered_and_all_five_portals_are_implemented(self) -> None:
        self.assertTrue(is_implemented_portal("indeed"))
        portal = get_portal("indeed")
        self.assertEqual(portal.capabilities.id, "indeed")
        self.assertEqual(portal.capabilities.discovery_mode, "search")
        self.assertEqual(portal.capabilities.login_mode, "plain_browser")
        self.assertFalse(portal.capabilities.supports_profile_refresh)
        self.assertEqual(portal.capabilities.default_daily_cap, 15)
        catalog = list_portal_catalog()
        self.assertEqual([item["id"] for item in catalog][:5], ["naukri", "foundit", "instahyre", "cutshort", "indeed"])
        self.assertTrue(all(item["implemented"] for item in catalog[:5]))


class IndeedBrowserTestCase(BrowserTestCase):
    def setUp(self) -> None:
        super().setUp()
        patcher = patch.object(indeed, "human_delay", lambda *_a: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.portal = IndeedPortal()

    def apply_indeed(self, body: str, *, dry_run: bool = False, status: int = 200, solver=None) -> ApplyOutcome:
        self.serve(body, status)
        if solver is None:
            solver = MagicMock()
            solver.solve.return_value = ResolutionResult("Yes", "llm", 90.0)
        return self.portal.apply_to_job(self.page, JOB, solver, dry_run=dry_run)


class TestIndeedApplyFlows(IndeedBrowserTestCase):
    def test_multi_page_smartapply_wizard_submits_and_confirms(self) -> None:
        """Walks Resume -> Multi-question screening -> Review -> Final Submit -> Post-Apply."""
        pages = {
            "https://in.indeed.com/viewjob": nav_apply_page("https://smartapply.indeed.com/beta/indeedapply/form/resume"),
            "/form/resume": (
                '<title>Indeed Apply</title><div class="ia-BasePage-content">'
                '<h1>Add a resume for the employer</h1>'
                '<input type="radio" name="res" id="r1" checked><label for="r1">My_Resume.pdf</label>'
                '<button class="ia-continueButton" onclick="location=\'/beta/indeedapply/form/questions\'">Continue</button></div>'
            ),
            "/form/questions": (
                '<title>Indeed Apply</title><div class="ia-BasePage-content">'
                '<h1>Questions from the employer</h1>'
                '<div class="ia-Questions-item">'
                '<label>Do you have React experience?</label>'
                '<input type="radio" name="q1" id="y"><label for="y">Yes</label>'
                '<input type="radio" name="q1" id="n"><label for="n">No</label></div>'
                '<div class="ia-Questions-item">'
                '<label for="yrs">Years of TypeScript experience?</label>'
                '<input type="number" id="yrs"></div>'
                '<button class="ia-continueButton" onclick="location=\'/beta/indeedapply/form/review\'">Review your application</button></div>'
            ),
            "/form/review": (
                '<title>Indeed Apply</title><div class="ia-BasePage-content">'
                '<h1>Review your application</h1>'
                '<button onclick="location=\'/beta/indeedapply/form/post-apply\'">Submit your application</button></div>'
            ),
            "/form/post-apply": (
                '<title>Application submitted</title><div class="ia-PostApply-header">'
                '<h1>Your application has been submitted!</h1></div>'
            ),
        }

        def route_wizard(route) -> None:
            url = route.request.url
            for key, html in pages.items():
                if key in url:
                    route.fulfill(status=200, content_type="text/html", body=html)
                    return
            route.fulfill(status=200, content_type="text/html", body="<title>Other</title>")

        self.page.route("**/*", route_wizard)
        solver = MagicMock()
        solver.solve.side_effect = [
            ResolutionResult("Yes", "llm", 95.0),
            ResolutionResult("4", "profile", 100.0),
        ]
        outcome = self.portal.apply_to_job(self.page, JOB, solver)
        self.assertEqual(outcome.status, "applied")
        self.assertEqual(solver.solve.call_count, 2)
        self.assertIn("2 question(s)", outcome.reason)

    def test_intermediate_continue_without_final_submit_never_counts_as_applied(self) -> None:
        pages = {
            "https://in.indeed.com/viewjob": nav_apply_page("https://smartapply.indeed.com/beta/indeedapply/form/resume"),
            "/form/resume": (
                '<title>Indeed Apply</title><div class="ia-BasePage-content">'
                '<h1>Add a resume for the employer</h1>'
                '<button class="ia-continueButton" onclick="location=\'/beta/indeedapply/form/review\'">Continue</button></div>'
            ),
            "/form/review": (
                '<title>Indeed Apply</title><div class="ia-BasePage-content">'
                '<h1>Review your application</h1>'
                '<button onclick="window.submits=(window.submits||0)+1">Submit your application</button></div>'
            ),
        }

        def route_wizard(route) -> None:
            url = route.request.url
            for key, html in pages.items():
                if key in url:
                    route.fulfill(status=200, content_type="text/html", body=html)
                    return
            route.fulfill(status=200, content_type="text/html", body="<title>Other</title>")

        self.page.route("**/*", route_wizard)
        outcome = self.portal.apply_to_job(self.page, JOB, MagicMock())
        self.assertEqual(outcome.status, "unconfirmed")

    def test_final_submit_confirmed_by_post_api(self) -> None:
        trigger = "fetch('/beta/api/v1/apply/submit', {method:'POST'})"
        pages = {
            "https://in.indeed.com/viewjob": nav_apply_page("https://smartapply.indeed.com/beta/indeedapply/form/review"),
            "/form/review": (
                f'<title>Review</title><div class="ia-BasePage-content"><h1>Review your application</h1>'
                f'<button onclick="{trigger}">Submit your application</button></div>'
            ),
        }

        def respond(route) -> None:
            url = route.request.url
            if "/apply/submit" in url:
                route.fulfill(status=200, content_type="application/json", body='{"submitted":true}')
                return
            for key, html in pages.items():
                if key in url:
                    route.fulfill(status=200, content_type="text/html", body=html)
                    return
            route.fulfill(status=200, content_type="text/html", body="<title>Other</title>")

        self.page.route("**/*", respond)
        outcome = self.portal.apply_to_job(self.page, JOB, MagicMock())
        self.assertEqual(outcome.status, "applied")

    def test_popup_smartapply_tab_and_external_ats_popup_tab(self) -> None:
        # 1. SmartApply opened in a popup tab completes and closes cleanly.
        def route_smartapply_popup(route) -> None:
            url = route.request.url
            if "/viewjob" in url:
                route.fulfill(
                    status=200,
                    content_type="text/html",
                    body=nav_apply_page("https://smartapply.indeed.com/beta/indeedapply/form/review", popup=True),
                )
            elif "/form/review" in url:
                route.fulfill(
                    status=200,
                    content_type="text/html",
                    body='<title>Review</title><div class="ia-BasePage-content"><h1>Review your application</h1>'
                    '<button onclick="location=\'/beta/indeedapply/form/post-apply\'">Submit your application</button></div>',
                )
            else:
                route.fulfill(status=200, content_type="text/html", body="<title>Done</title><h1>Your application has been submitted</h1>")

        self.page.context.route("**/*", route_smartapply_popup)
        try:
            outcome = self.portal.apply_to_job(self.page, JOB, MagicMock())
            self.assertEqual(outcome.status, "applied")
            self.assertEqual(len(self.page.context.pages), 1)
        finally:
            self.page.context.unroute("**/*")

        # 2. External ATS opened in a popup tab returns skipped_external and closes cleanly.
        def route_external_popup(route) -> None:
            url = route.request.url
            if "/viewjob" in url:
                route.fulfill(
                    status=200,
                    content_type="text/html",
                    body=nav_apply_page("https://careers.acme.example/apply", popup=True),
                )
            else:
                route.fulfill(status=200, content_type="text/html", body="<title>Acme Careers</title><h1>Apply on Acme</h1>")

        self.page.context.route("**/*", route_external_popup)
        try:
            outcome_ext = self.portal.apply_to_job(self.page, JOB, MagicMock())
            self.assertEqual(outcome_ext.status, "skipped_external")
            self.assertEqual(len(self.page.context.pages), 1)
        finally:
            self.page.context.unroute("**/*")

    def test_mid_wizard_turnstile_returns_blocked(self) -> None:
        def route_blocked(route) -> None:
            if "/viewjob" in route.request.url:
                route.fulfill(
                    status=200,
                    content_type="text/html",
                    body=nav_apply_page("https://smartapply.indeed.com/beta/indeedapply/form/resume"),
                )
            else:
                route.fulfill(
                    status=200,
                    content_type="text/html",
                    body='<title>Just a moment...</title><iframe src="https://challenges.cloudflare.com/turnstile"></iframe>',
                )

        self.page.route("**/*", route_blocked)
        outcome = self.portal.apply_to_job(self.page, JOB, MagicMock())
        self.assertEqual(outcome.status, "blocked")

    def test_unconfirmed_pages_never_report_applied(self) -> None:
        late = "setTimeout(() => document.body.insertAdjacentHTML('beforeend', `{}`), 40)"
        pages = {
            "nothing happens": apply_btn("Apply now"),
            "error toast": apply_btn("Apply now", "this.innerText='Try again later'"),
            "button disabled only": apply_btn("Apply now", "this.disabled=true"),
            "similar job applied": apply_btn("Apply now", late.format("<aside><span>Applied</span></aside>")),
        }
        with patch.object(indeed, "human_delay", lambda *_a: self.page.wait_for_timeout(60)):
            for name, body in pages.items():
                with self.subTest(name):
                    outcome = self.apply_indeed(body)
                    self.assertEqual(outcome.status, "unconfirmed", outcome)
                    self.page.unroute("**/*")

    def test_on_submit_failure_prevents_click(self) -> None:
        self.serve(apply_btn("Apply now", "this.innerText='Applied'"))
        failing = MagicMock(side_effect=OSError("disk full"))
        outcome = self.portal.apply_to_job(self.page, JOB, MagicMock(), on_submit=failing)
        self.assertEqual(outcome.status, "failed")
        self.assertIsNone(self.page.evaluate("window.clicks ?? null"))

    def test_dry_run_external_already_applied_blocked_and_login(self) -> None:
        self.assertEqual(self.apply_indeed(apply_btn("Apply now"), dry_run=True).status, "dry_run")
        self.assertIsNone(self.page.evaluate("window.clicks ?? null"))
        self.assertEqual(
            self.apply_indeed('<div id="applyButtonLinkContainer"><a href="https://careers.acme.example/1">Apply on company site</a></div>').status,
            "skipped_external",
        )
        self.assertEqual(self.apply_indeed('<span class="applied-badge">Applied</span>').status, "already_applied_on_site")
        self.assertEqual(self.apply_indeed("<h1>Forbidden</h1>", status=403).status, "blocked")
        with self.assertRaises(SessionExpiredError):
            self.apply_indeed(apply_btn("Sign in to apply"), dry_run=True)

    def test_ai_limit_and_unknown_question_abort_before_continue(self) -> None:
        def make_route(question: str):
            def route(r) -> None:
                if "/viewjob" in r.request.url:
                    r.fulfill(
                        status=200,
                        content_type="text/html",
                        body=nav_apply_page("https://smartapply.indeed.com/beta/indeedapply/form/questions"),
                    )
                else:
                    r.fulfill(
                        status=200,
                        content_type="text/html",
                        body=(
                            f'<title>Questions</title><div class="ia-BasePage-content">'
                            f'<div class="ia-Questions-item"><label for="q">{question}</label><input type="text" id="q"></div>'
                            f'<button class="ia-continueButton" onclick="window.continued=true">Continue</button></div>'
                        ),
                    )
            return route

        self.page.route("**/*", make_route("Expected CTC?"))
        limited_solver = MagicMock()
        limited_solver.solve.side_effect = AiLimitError("Gemini API limit reached")
        res = self.portal.apply_to_job(self.page, JOB, limited_solver)
        self.assertEqual(res.status, "ai_limit")
        self.assertIsNone(self.page.evaluate("window.continued ?? null"))

        self.page.unroute("**/*")
        self.page.route("**/*", make_route("Favorite quote?"))
        unknown_solver = MagicMock()
        unknown_solver.solve.return_value = ResolutionResult(None, "unknown", 0.0)
        res2 = self.portal.apply_to_job(self.page, JOB, unknown_solver)
        self.assertEqual(res2.status, "skipped_unknown_question")
        self.assertIsNone(self.page.evaluate("window.continued ?? null"))

    def test_check_job_extracts_skills_and_description(self) -> None:
        jd = "Architect modern React TypeScript frontends with strong automated Playwright tests. " * 4
        self.serve(
            '<div class="jobsearch-JobMetadataHeader-item">₹12,00,000 - ₹18,00,000 a year</div>'
            '<div data-testid="jobsearch-OtherJobDetailsContainer">'
            '<li>React</li><li>TypeScript</li><li>Full-time</li><li>Day shift</li>'
            '<li>Hybrid work</li><li>Health insurance</li><li>₹15 LPA</li></div>'
            f'<div id="jobDescriptionText">{jd}</div>'
            f'{apply_btn("Apply now")}'
        )
        outcome = self.portal.check_job(self.page, JOB)
        self.assertEqual(outcome.status, "ready")
        self.assertTrue(outcome.description.startswith("Key Skills: React, TypeScript\n"), outcome.description)
        self.assertNotIn("Full-time", outcome.description)
        self.assertNotIn("Day shift", outcome.description)
        self.assertNotIn("Health insurance", outcome.description)
        self.assertIn("Playwright", outcome.description)


class TestIndeedSessionAndSearch(IndeedBrowserTestCase):
    def test_verify_session_logged_in_logged_out_and_turnstile(self) -> None:
        self.serve("<div>Saved and Applied Jobs</div>", title="My Jobs | Indeed")
        self.assertTrue(self.portal.verify_session(self.page))

        self.page.unroute("**/*")
        self.page.route(
            "**/*",
            lambda r: r.fulfill(content_type="text/html", body="<script>location='https://secure.indeed.com/auth'</script>")
            if "/myjobs" in r.request.url
            else r.fulfill(content_type="text/html", body="<title>Sign In | Indeed</title>"),
        )
        self.assertFalse(self.portal.verify_session(self.page))

        self.page.unroute("**/*")
        self.serve('<div class="cf-turnstile"></div>', title="Additional Verification Required")
        with self.assertRaises(SiteBlockedError):
            self.portal.verify_session(self.page)

    def test_refresh_profile_returns_false_cleanly(self) -> None:
        self.assertFalse(self.portal.refresh_profile(self.page, dry_run=True))
        self.assertFalse(self.portal.refresh_profile(self.page, dry_run=False))

    def test_collect_jobs_dedupes_sponsored_filters_age_and_paginates(self) -> None:
        def card(jk: str, title: str, company: str, loc: str, posted: str) -> str:
            return (
                f'<div class="job_seen_beacon" data-jk="{jk}">'
                f'<h2 class="jobTitle"><a data-jk="{jk}" href="/rc/clk?jk={jk}">{title}</a></h2>'
                f'<span data-testid="company-name">{company}</span>'
                f'<div data-testid="text-location">{loc}</div>'
                f'<span data-testid="myJobsStateDate">{posted}</span>'
                f'<div class="job-snippet">Build React UI components</div></div>'
            )

        page2 = (
            card("jk333344445555cc", "React UI Engineer", "Zerodha", "Bengaluru", "1 day ago")
            + '<a data-testid="pagination-page-next" aria-disabled="true">Next</a>'
        ).replace('"', "&quot;")
        page1 = (
            card("jk111122223333aa", "Senior React Dev", "Razorpay", "Bengaluru", "Just posted")
            + card("jk111122223333aa", "Senior React Dev (Sponsored)", "Razorpay", "Bengaluru", "Just posted")
            + card("jk222233334444bb", "Old React Dev", "Cred", "Bengaluru", "10 days ago")
            + f'<a data-testid="pagination-page-next" onclick="document.body.innerHTML=this.dataset.p2" data-p2="{page2}">Next</a>'
        )
        self.serve(page1)
        cfg = SearchConfig(
            queries=("React Developer",),
            locations=("Bengaluru",),
            experience_years=4,
            freshness_value=3,
            freshness_unit="days",
            freshness_days=3,
            max_pages_per_query=3,
        )
        jobs = self.portal.collect_jobs(self.page, cfg)
        self.assertEqual([j.job_id for j in jobs], ["indeed:jk111122223333aa", "indeed:jk333344445555cc"])
        self.assertEqual(jobs[0].url, "https://in.indeed.com/viewjob?jk=jk111122223333aa")
        self.assertEqual(jobs[0].platform, "indeed")

    def test_end_to_end_naukri_and_indeed_dedupe_and_turnstile_isolation(self) -> None:
        """Verifies cross-portal dedupe with real IndeedPortal, and Turnstile fault isolation."""
        with tempfile.TemporaryDirectory() as folder:
            tracker = JobTracker(Path(folder) / "applied_jobs.json")
            naukri_jobs = [JobListing("900", "Frontend Engineer", "Razorpay Pvt Ltd", "", "", "https://www.naukri.com/j-900", "Frontend")]
            indeed_pages = {
                "/myjobs": "<title>My Jobs | Indeed</title><div>My Jobs</div>",
                "/jobs?": (
                    '<title>Jobs</title>'
                    '<div class="job_seen_beacon" data-jk="jk111122223333aa">'
                    '<h2 class="jobTitle"><a data-jk="jk111122223333aa" href="/viewjob?jk=jk111122223333aa">Frontend Engineer (Remote)</a></h2>'
                    '<span data-testid="company-name">Razorpay</span><span data-testid="myJobsStateDate">Today</span></div>'
                    '<div class="job_seen_beacon" data-jk="jk444455556666dd">'
                    '<h2 class="jobTitle"><a data-jk="jk444455556666dd" href="/viewjob?jk=jk444455556666dd">React Engineer</a></h2>'
                    '<span data-testid="company-name">Atlassian</span><span data-testid="myJobsStateDate">Today</span></div>'
                ),
                "jk=jk444455556666dd": nav_apply_page("https://smartapply.indeed.com/beta/indeedapply/form/review"),
                "/form/review": (
                    '<title>Review</title><div class="ia-BasePage-content"><h1>Review your application</h1>'
                    '<button onclick="location=\'/beta/indeedapply/form/post-apply\'">Submit your application</button></div>'
                ),
                "/form/post-apply": "<title>Done</title><h1>Your application has been submitted</h1>",
            }

            def route_indeed(route) -> None:
                url = route.request.url
                for key, body in indeed_pages.items():
                    if key in url:
                        route.fulfill(status=200, content_type="text/html", body=body)
                        return
                route.fulfill(status=200, content_type="text/html", body="<title>Other</title>")

            self.page.route("**/*", route_indeed)
            fake_ctx = MagicMock()
            fake_ctx.__enter__.return_value = (None, self.page)
            fake_ctx.__exit__.return_value = False
            automation = runner.AutomationRunner(tracker)
            with (
                patch.object(runner, "open_browser", return_value=fake_ctx),
                patch.object(runner, "verify_session", return_value=True),
                patch.object(runner, "refresh_profile", return_value=True),
                patch.object(runner, "collect_jobs", return_value=naukri_jobs),
                patch.object(runner, "safe_apply_to_job", return_value=ApplyOutcome("applied", "ok")),
                patch.multiple(
                    config,
                    ENABLED_PORTALS=["naukri", "indeed"],
                    ENABLE_PROFILE_REFRESH=False,
                    RESUME_MATCH_FILTER_ENABLED=False,
                    MIN_DELAY_SECONDS=0.0,
                    MAX_DELAY_SECONDS=0.0,
                    SEARCH_QUERIES=["React"],
                    TARGET_LOCATIONS=["Bengaluru"],
                    SMTP_USER="",
                ),
            ):
                automation.run_here(dry_run=False)

            self.assertIsNone(automation.error)
            self.assertEqual(tracker.get_job("900")["status"], "applied")
            self.assertEqual(tracker.get_job("indeed:jk111122223333aa")["status"], "skipped_cross_portal_duplicate")
            self.assertEqual(tracker.get_job("indeed:jk444455556666dd")["status"], "applied")
            self.assertEqual(tracker.get_today_cap_usage("naukri"), 1)
            self.assertEqual(tracker.get_today_cap_usage("indeed"), 1)

            # Second run: Indeed hits Turnstile, but Naukri still succeeds cleanly via fault isolation.
            self.page.unroute("**/*")
            self.serve('<iframe src="https://challenges.cloudflare.com/turnstile"></iframe>', title="Just a moment...")
            naukri_jobs_2 = [JobListing("901", "UI Engineer", "Swiggy", "", "", "https://www.naukri.com/j-901", "Frontend")]
            automation2 = runner.AutomationRunner(tracker)
            with (
                patch.object(runner, "open_browser", return_value=fake_ctx),
                patch.object(runner, "verify_session", return_value=True),
                patch.object(runner, "refresh_profile", return_value=True),
                patch.object(runner, "collect_jobs", return_value=naukri_jobs_2),
                patch.object(runner, "safe_apply_to_job", return_value=ApplyOutcome("applied", "ok")),
                patch.multiple(
                    config,
                    ENABLED_PORTALS=["indeed", "naukri"],
                    ENABLE_PROFILE_REFRESH=False,
                    RESUME_MATCH_FILTER_ENABLED=False,
                    MIN_DELAY_SECONDS=0.0,
                    MAX_DELAY_SECONDS=0.0,
                    SEARCH_QUERIES=["React"],
                    TARGET_LOCATIONS=["Bengaluru"],
                    SMTP_USER="",
                ),
            ):
                automation2.run_here(dry_run=False)

            self.assertIsNone(automation2.error)
            self.assertEqual(tracker.get_job("901")["status"], "applied")


if __name__ == "__main__":
    unittest.main()
