"""Tests for the Foundit.in portal adapter using real headless Chromium against local mock pages."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import config
from core import runner
from core.browser import SessionExpiredError, SiteBlockedError
from core.portals import foundit
from core.portals.base import ApplyOutcome, JobListing, SearchConfig
from core.portals.foundit import (
    FounditPortal,
    build_search_url,
    extract_job_description_from_page,
    extract_job_id_from_url,
)
from core.portals.registry import get_portal, is_implemented_portal
from core.questionnaire import AiLimitError, ResolutionResult
from core.tracker import JobTracker
from tests.test_browser_flows import BrowserTestCase

JOB_ID = "554901"
JOB = JobListing(
    f"foundit:{JOB_ID}",
    "Senior React Developer",
    "Swiggy",
    "Hyderabad",
    "4-7 Years",
    f"https://www.foundit.in/job/senior-react-developer-swiggy-hyderabad-{JOB_ID}",
    "React Developer",
    platform="foundit",
    external_job_id=JOB_ID,
)
OPEN_MODAL = "document.getElementById('m').style.display='block'"
RADIOS = "<input type=radio name=q id=y><label for=y>Yes</label><input type=radio name=q id=n><label for=n>No</label>"


def apply_btn(label: str, onclick: str = "") -> str:
    return f'<button id="applyNowBtn" onclick="window.clicks=(window.clicks||0)+1;{onclick}">{label}</button>'


def modal(question: str, on_submit: str = "") -> str:
    return (
        f'<div class="applyModal" id="m" style="display:none">'
        f'<p class="question-title">{question}</p>{RADIOS}'
        f'<button onclick="window.submits=(window.submits||0)+1;{on_submit}">Submit</button></div>'
    )


class TestFounditHelpers(unittest.TestCase):
    def test_build_search_url_and_freshness_buckets(self) -> None:
        self.assertEqual(
            build_search_url("React Developer", "Hyderabad", experience=4, freshness_days=2),
            "https://www.foundit.in/srp/results?query=React+Developer&locations=Hyderabad&experienceRanges=4~4&jobFreshness=3",
        )
        self.assertEqual(
            build_search_url("Python", "", experience=0, freshness_days=1),
            "https://www.foundit.in/srp/results?query=Python&experienceRanges=0~0&jobFreshness=1",
        )
        self.assertIn("jobFreshness=30", build_search_url("Java", freshness_days=45))

    def test_extract_job_id_from_url(self) -> None:
        self.assertEqual(extract_job_id_from_url(JOB.url), JOB_ID)
        self.assertEqual(extract_job_id_from_url("https://www.foundit.in/job?jobId=998877"), "998877")
        self.assertEqual(extract_job_id_from_url("https://www.foundit.in/job/no-id"), "")

    def test_foundit_is_registered_by_default(self) -> None:
        self.assertTrue(is_implemented_portal("foundit"))
        portal = get_portal("foundit")
        self.assertEqual(portal.capabilities.id, "foundit")
        self.assertEqual(portal.capabilities.login_mode, "plain_browser")
        self.assertTrue(portal.capabilities.supports_profile_refresh)


class FounditBrowserTestCase(BrowserTestCase):
    def setUp(self) -> None:
        super().setUp()
        patcher = patch.object(foundit, "human_delay", lambda *_a: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.portal = FounditPortal()

    def apply_foundit(self, body: str, *, dry_run: bool = False, status: int = 200, solver=None) -> ApplyOutcome:
        self.serve(body, status)
        if solver is None:
            solver = MagicMock()
            solver.solve.return_value = ResolutionResult("Yes", "llm", 90.0)
        return self.portal.apply_to_job(self.page, JOB, solver, dry_run=dry_run)


class TestFounditApplyFlows(FounditBrowserTestCase):
    def test_quick_apply_confirmed_by_button_text(self) -> None:
        outcome = self.apply_foundit(apply_btn("Quick Apply", "this.innerText='Applied'"))
        self.assertEqual(outcome.status, "applied")

    def test_quick_apply_confirmed_by_post_api(self) -> None:
        trigger = "fetch('/api/quickapply', {method:'POST'})"
        html = f"<html><title>Job</title><body>{apply_btn('Apply Now', trigger)}</body></html>"

        def respond(route) -> None:
            if "/api/quickapply" in route.request.url:
                route.fulfill(status=200, content_type="application/json", body='{"ok":true}')
            else:
                route.fulfill(status=200, content_type="text/html", body=html)

        self.page.route("**/*", respond)
        with patch.object(foundit, "human_delay", lambda *_a: self.page.wait_for_timeout(250)):
            outcome = self.portal.apply_to_job(self.page, JOB, MagicMock())
        self.assertEqual(outcome.status, "applied")

    def test_screening_modal_submits_and_confirms(self) -> None:
        done = "document.body.innerHTML='<div>You have successfully applied for this job</div>'"
        outcome = self.apply_foundit(apply_btn("Apply Now", OPEN_MODAL) + modal("Do you know React?", done))
        self.assertEqual(outcome.status, "applied")

    def test_unconfirmed_pages_never_report_applied(self) -> None:
        late = "setTimeout(() => document.body.insertAdjacentHTML('beforeend', `{}`), 40)"
        pages = {
            "nothing happens": apply_btn("Apply Now"),
            "error toast": apply_btn("Apply Now", "this.innerText='Try again later'"),
            "button disabled only": apply_btn("Apply Now", "this.disabled=true"),
            "similar job applied": apply_btn("Apply Now", late.format("<aside><span>Applied</span></aside>")),
            "question asking applied": apply_btn("Apply Now", OPEN_MODAL) + modal("Have you applied here before?"),
            "modal closes without confirmation": apply_btn("Apply Now", OPEN_MODAL) + modal("React?", "this.parentNode.remove()"),
        }
        with patch.object(foundit, "human_delay", lambda *_a: self.page.wait_for_timeout(60)):
            for name, body in pages.items():
                with self.subTest(name):
                    outcome = self.apply_foundit(body)
                    self.assertEqual(outcome.status, "unconfirmed", outcome)
                    self.page.unroute("**/*")

    def test_on_submit_failure_prevents_click(self) -> None:
        self.serve(apply_btn("Apply Now", "this.innerText='Applied'"))
        failing = MagicMock(side_effect=OSError("disk full"))
        outcome = self.portal.apply_to_job(self.page, JOB, MagicMock(), on_submit=failing)
        self.assertEqual(outcome.status, "failed")
        self.assertIsNone(self.page.evaluate("window.clicks ?? null"))

    def test_dry_run_external_already_applied_and_login_button(self) -> None:
        self.assertEqual(self.apply_foundit(apply_btn("Quick Apply"), dry_run=True).status, "dry_run")
        self.assertIsNone(self.page.evaluate("window.clicks ?? null"))
        self.assertEqual(self.apply_foundit(apply_btn("Apply on company site")).status, "skipped_external")
        self.assertEqual(self.apply_foundit("<span>Applied</span>").status, "already_applied_on_site")
        with self.assertRaises(SessionExpiredError):
            self.apply_foundit(apply_btn("Login to Apply"), dry_run=True)

    def test_ai_limit_and_unknown_question_leave_modal_unsubmitted(self) -> None:
        limited_solver = MagicMock()
        limited_solver.solve.side_effect = AiLimitError("Gemini API limit reached")
        res = self.apply_foundit(apply_btn("Apply Now", OPEN_MODAL) + modal("Notice period?"), solver=limited_solver)
        self.assertEqual(res.status, "ai_limit")
        self.assertIsNone(self.page.evaluate("window.submits ?? null"))

        unknown_solver = MagicMock()
        unknown_solver.solve.return_value = ResolutionResult(None, "unknown", 0.0)
        res2 = self.apply_foundit(apply_btn("Apply Now", OPEN_MODAL) + modal("Favorite color?"), solver=unknown_solver)
        self.assertEqual(res2.status, "skipped_unknown_question")
        self.assertIsNone(self.page.evaluate("window.submits ?? null"))

    def test_check_job_extracts_skills_and_description(self) -> None:
        jd = "We build modern React web applications with TypeScript and GraphQL. " * 4
        self.serve(
            f'<div class="job-skills"><li>React</li><li>TypeScript</li></div>'
            f'<div id="jobDescription">{jd}</div>'
            f'{apply_btn("Quick Apply")}'
        )
        outcome = self.portal.check_job(self.page, JOB)
        self.assertEqual(outcome.status, "ready")
        self.assertTrue(outcome.description.startswith("Key Skills: React, TypeScript\n"))
        self.assertIn("GraphQL", extract_job_description_from_page(self.page))


class TestFounditSessionSearchAndRefresh(FounditBrowserTestCase):
    def test_verify_session_logged_in_logged_out_and_blocked(self) -> None:
        self.serve("<div>My Seeker Profile</div>", title="Foundit Profile")
        self.assertTrue(self.portal.verify_session(self.page))

        self.page.unroute("**/*")
        self.page.route(
            "**/*",
            lambda r: r.fulfill(content_type="text/html", body="<script>location='/rio/login'</script>")
            if "/seeker/" in r.request.url
            else r.fulfill(content_type="text/html", body="<title>Login</title>"),
        )
        self.assertFalse(self.portal.verify_session(self.page))

        self.page.unroute("**/*")
        self.serve('<iframe src="https://challenges.cloudflare.com/turnstile"></iframe>', title="Just a moment...")
        with self.assertRaises(SiteBlockedError):
            self.portal.verify_session(self.page)

    def test_collect_jobs_filters_freshness_and_paginates(self) -> None:
        def card(jid: str, title: str, posted: str) -> str:
            return (
                f'<div class="srpResultCardContainer" data-job-id="{jid}">'
                f'<div class="jobTitle"><a href="/job/dev-{jid}">{title}</a></div>'
                f'<div class="companyName">Acme</div>'
                f'<div class="details location">Hyderabad</div>'
                f'<div class="experience">3-5 Years</div>'
                f'<div class="postedOn">{posted}</div>'
                f'<div class="skills"><a>React</a><a>TypeScript</a></div>'
                f'<div class="jobDesc">Build UI systems</div></div>'
            )

        page2 = (card("202", "React Dev", "2 hours ago") + '<button class="disabled">Next</button>').replace('"', "&quot;")
        page1 = (
            card("201", "Old Role", "5 days ago")
            + card("200", "Fresh Role", "Today")
            + f'<button onclick="document.body.innerHTML=this.dataset.page" data-page="{page2}">Next</button>'
        )
        self.serve(page1)
        cfg = SearchConfig(
            queries=("React Developer",),
            locations=("Hyderabad",),
            experience_years=4,
            freshness_value=48,
            freshness_unit="hours",
            freshness_days=2,
            max_pages_per_query=3,
        )
        jobs = self.portal.collect_jobs(self.page, cfg)
        self.assertEqual([j.job_id for j in jobs], ["foundit:200", "foundit:202"])
        self.assertEqual(jobs[0].platform, "foundit")
        self.assertEqual(jobs[0].skills, ("React", "TypeScript"))

    def test_profile_refresh_toggles_period_and_respects_dry_run(self) -> None:
        html = (
            '<div class="resumeHeadline"><button onclick="document.getElementById(\'dlg\').hidden=false">Edit</button></div>'
            '<div id="dlg" role="dialog" hidden><textarea name="headline">Senior React Dev</textarea>'
            '<button onclick="window.saved=document.querySelector(\'textarea\').value;document.getElementById(\'dlg\').hidden=true">Save</button></div>'
        )
        self.serve(html)
        self.assertTrue(self.portal.refresh_profile(self.page, dry_run=True))
        self.assertIsNone(self.page.evaluate("window.saved ?? null"))
        self.assertTrue(self.portal.refresh_profile(self.page, dry_run=False))
        self.assertEqual(self.page.evaluate("window.saved"), "Senior React Dev.")

        self.serve("<p>Unrelated layout</p>")
        self.assertFalse(self.portal.refresh_profile(self.page, dry_run=False))

    def test_end_to_end_naukri_and_foundit_run_with_deduplication(self) -> None:
        """Runs AutomationRunner across Naukri and real FounditPortal using mock Foundit pages."""
        with tempfile.TemporaryDirectory() as folder:
            tracker = JobTracker(Path(folder) / "applied_jobs.json")
            naukri_jobs = [JobListing("900", "Frontend Engineer", "Razorpay Pvt Ltd", "", "", "https://www.naukri.com/j-900", "Frontend")]
            foundit_pages = {
                "/seeker/profile": "<title>Profile</title><div>Profile</div>",
                "/srp/results": (
                    '<div class="srpResultCardContainer" data-job-id="701">'
                    '<div class="jobTitle"><a href="/job/frontend-razorpay-701">Frontend Engineer (Remote)</a></div>'
                    '<div class="companyName">Razorpay</div><div class="postedOn">Today</div></div>'
                    '<div class="srpResultCardContainer" data-job-id="702">'
                    '<div class="jobTitle"><a href="/job/react-zerodha-702">React Engineer</a></div>'
                    '<div class="companyName">Zerodha</div><div class="postedOn">Today</div></div>'
                ),
                "/job/react-zerodha-702": f'<title>Job</title>{apply_btn("Quick Apply", "this.innerText=\'Applied\'")}',
            }

            def route_foundit(route) -> None:
                url = route.request.url
                for path, body in foundit_pages.items():
                    if path in url:
                        route.fulfill(status=200, content_type="text/html", body=body)
                        return
                route.fulfill(status=200, content_type="text/html", body="<title>Other</title>")

            self.page.route("**/*", route_foundit)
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
                    ENABLED_PORTALS=["naukri", "foundit"],
                    ENABLE_PROFILE_REFRESH=False,
                    RESUME_MATCH_FILTER_ENABLED=False,
                    MIN_DELAY_SECONDS=0.0,
                    MAX_DELAY_SECONDS=0.0,
                    SEARCH_QUERIES=["Frontend", "React"],
                    TARGET_LOCATIONS=["Hyderabad"],
                    GMAIL_ADDRESS="",
                ),
            ):
                automation.run_here(dry_run=False)

            self.assertIsNone(automation.error)
            self.assertEqual(tracker.get_job("900")["status"], "applied")
            self.assertEqual(tracker.get_job("foundit:701")["status"], "skipped_cross_portal_duplicate")
            self.assertEqual(tracker.get_job("foundit:702")["status"], "applied")


if __name__ == "__main__":
    unittest.main()
