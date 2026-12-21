"""Tests for the Cutshort.io hybrid portal adapter using real headless Chromium."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import config
from core import runner
from core.browser import SessionExpiredError, SiteBlockedError
from core.portals import cutshort
from core.portals.base import ApplyOutcome, JobListing, SearchConfig
from core.portals.cutshort import (
    CutshortPortal,
    _is_apply_api_success,
    build_search_url,
    extract_job_id_from_url,
)
from core.portals.registry import get_portal, is_implemented_portal, list_portal_catalog
from core.questionnaire import AiLimitError, ResolutionResult
from core.tracker import JobTracker
from tests.test_browser_flows import BrowserTestCase

JOB_ID = "xK9pQ2mN"
JOB = JobListing(
    f"cutshort:{JOB_ID}",
    "Senior React Developer",
    "Razorpay",
    "Bengaluru",
    "4-7 Years",
    f"https://cutshort.io/job/Senior-React-Developer-Bengaluru-Razorpay-{JOB_ID}",
    "React Developer",
    platform="cutshort",
    external_job_id=JOB_ID,
)
OPEN_MODAL = "document.getElementById('m').style.display='block'"
RADIOS = "<input type=radio name=q id=y><label for=y>Yes</label><input type=radio name=q id=n><label for=n>No</label>"


def apply_btn(label: str = "Apply Now", onclick: str = "") -> str:
    return f'<button id="apply-button" onclick="window.clicks=(window.clicks||0)+1;{onclick}">{label}</button>'


def chat_modal(question: str, on_submit: str = "", *, text_input: bool = False) -> str:
    control = '<input type="text" id="ans" placeholder="Your answer">' if text_input else RADIOS
    return (
        f'<div class="chatDrawer" id="m" style="display:none">'
        f'<p class="chat-question">{question}</p>{control}'
        f'<button onclick="window.submits=(window.submits||0)+1;{on_submit}">Send</button></div>'
    )


def confirm_modal(on_confirm: str = "") -> str:
    return (
        f'<div class="applyModal" id="m" style="display:none">'
        f'<p>Send your application to Razorpay?</p>'
        f'<button onclick="window.confirms=(window.confirms||0)+1;{on_confirm}">Confirm</button></div>'
    )


class TestCutshortHelpers(unittest.TestCase):
    def test_build_search_url_variants(self) -> None:
        self.assertEqual(
            build_search_url("React Developer", "Bengaluru", experience=4),
            "https://cutshort.io/jobs/react-developer-jobs-in-bengaluru?minExp=4",
        )
        self.assertEqual(
            build_search_url("Python Jobs", "", experience=0),
            "https://cutshort.io/jobs/python-jobs",
        )

    def test_extract_job_id_from_url_variants(self) -> None:
        self.assertEqual(extract_job_id_from_url(JOB.url), JOB_ID)
        self.assertEqual(
            extract_job_id_from_url("https://cutshort.io/job/11112222333344445555aaaa"),
            "11112222333344445555aaaa",
        )
        self.assertEqual(extract_job_id_from_url("https://cutshort.io/user/jobs?jobId=ab12CD34"), "ab12CD34")
        self.assertEqual(extract_job_id_from_url("https://cutshort.io/job/react-developer"), "")
        self.assertEqual(extract_job_id_from_url("https://cutshort.io/job/no-id"), "")

    def test_apply_api_success_matcher(self) -> None:
        self.assertTrue(_is_apply_api_success("https://cutshort.io/api/jobs/xK9pQ2mN/apply", "POST", 200))
        self.assertTrue(_is_apply_api_success("https://cutshort.io/api/applications", "PUT", 201))
        self.assertFalse(_is_apply_api_success("https://cutshort.io/api/applications", "GET", 200))
        self.assertFalse(_is_apply_api_success("https://cutshort.io/api/jobs/xK9pQ2mN/not-interested", "POST", 200))
        self.assertFalse(_is_apply_api_success("https://cutshort.io/api/jobs/xK9pQ2mN/withdraw", "POST", 200))
        self.assertFalse(_is_apply_api_success("https://cutshort.io/api/jobs/xK9pQ2mN/apply", "POST", 500))

    def test_cutshort_is_registered_by_default_in_catalog_order(self) -> None:
        self.assertTrue(is_implemented_portal("cutshort"))
        portal = get_portal("cutshort")
        self.assertEqual(portal.capabilities.id, "cutshort")
        self.assertEqual(portal.capabilities.discovery_mode, "hybrid")
        self.assertEqual(portal.capabilities.login_mode, "plain_browser")
        self.assertFalse(portal.capabilities.supports_profile_refresh)
        self.assertEqual(portal.capabilities.default_daily_cap, 15)
        self.assertEqual([item["id"] for item in list_portal_catalog()][:5], ["naukri", "foundit", "instahyre", "cutshort", "indeed"])


class CutshortBrowserTestCase(BrowserTestCase):
    def setUp(self) -> None:
        super().setUp()
        patcher = patch.object(cutshort, "human_delay", lambda *_a: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.portal = CutshortPortal()

    def apply_cutshort(self, body: str, *, dry_run: bool = False, status: int = 200, solver=None) -> ApplyOutcome:
        self.serve(body, status)
        if solver is None:
            solver = MagicMock()
            solver.solve.return_value = ResolutionResult("Yes", "llm", 90.0)
        return self.portal.apply_to_job(self.page, JOB, solver, dry_run=dry_run)


class TestCutshortApplyFlows(CutshortBrowserTestCase):
    def test_direct_apply_confirmed_by_button_text(self) -> None:
        outcome = self.apply_cutshort(apply_btn("Apply Now", "this.innerText='Applied'"))
        self.assertEqual(outcome.status, "applied")

    def test_direct_apply_confirmed_by_post_api(self) -> None:
        trigger = "fetch('/api/applications', {method:'POST'})"
        html = f"<html><title>Job</title><body>{apply_btn('Apply Now', trigger)}</body></html>"

        def respond(route) -> None:
            if "/api/applications" in route.request.url:
                route.fulfill(status=201, content_type="application/json", body='{"ok":true}')
            else:
                route.fulfill(status=200, content_type="text/html", body=html)

        self.page.route("**/*", respond)
        with patch.object(cutshort, "human_delay", lambda *_a: self.page.wait_for_timeout(250)):
            outcome = self.portal.apply_to_job(self.page, JOB, MagicMock())
        self.assertEqual(outcome.status, "applied")

    def test_confirmation_modal_clicks_confirm_and_succeeds(self) -> None:
        done = "document.body.innerHTML='<div>Application sent to Razorpay</div>'"
        outcome = self.apply_cutshort(apply_btn("Apply Now", OPEN_MODAL) + confirm_modal(done))
        self.assertEqual(outcome.status, "applied")
        self.assertEqual(self.page.evaluate("window.confirms"), 1)

    def test_chat_drawer_fills_text_answer_and_confirms(self) -> None:
        solver = MagicMock()
        solver.solve.return_value = ResolutionResult("https://linkedin.com/in/dev", "profile", 100.0)
        done = (
            "window.sentVal=document.getElementById('ans').value;"
            "document.body.innerHTML='<div>You have successfully applied</div>'"
        )
        outcome = self.apply_cutshort(
            apply_btn("Apply Now", OPEN_MODAL) + chat_modal("Share your LinkedIn URL", done, text_input=True),
            solver=solver,
        )
        self.assertEqual(outcome.status, "applied")
        self.assertEqual(self.page.evaluate("window.sentVal"), "https://linkedin.com/in/dev")

    def test_unconfirmed_pages_never_report_applied(self) -> None:
        late = "setTimeout(() => document.body.insertAdjacentHTML('beforeend', `{}`), 40)"
        pages = {
            "nothing happens": apply_btn("Apply Now"),
            "error toast": apply_btn("Apply Now", "this.innerText='Try again later'"),
            "button disabled only": apply_btn("Apply Now", "this.disabled=true"),
            "similar job applied": apply_btn("Apply Now", late.format("<aside><span>Applied</span></aside>")),
            "question asking applied": apply_btn("Apply Now", OPEN_MODAL) + chat_modal("Have you applied here before?"),
            "modal closes without confirmation": apply_btn("Apply Now", OPEN_MODAL) + confirm_modal("this.parentNode.remove()"),
        }
        with patch.object(cutshort, "human_delay", lambda *_a: self.page.wait_for_timeout(60)):
            for name, body in pages.items():
                with self.subTest(name):
                    outcome = self.apply_cutshort(body)
                    self.assertEqual(outcome.status, "unconfirmed", outcome)
                    self.page.unroute("**/*")

    def test_on_submit_failure_prevents_click(self) -> None:
        self.serve(apply_btn("Apply Now", "this.innerText='Applied'"))
        failing = MagicMock(side_effect=OSError("disk full"))
        outcome = self.portal.apply_to_job(self.page, JOB, MagicMock(), on_submit=failing)
        self.assertEqual(outcome.status, "failed")
        self.assertIsNone(self.page.evaluate("window.clicks ?? null"))

    def test_dry_run_external_interested_already_applied_blocked_and_login(self) -> None:
        self.assertEqual(self.apply_cutshort(apply_btn("Apply Now"), dry_run=True).status, "dry_run")
        self.assertIsNone(self.page.evaluate("window.clicks ?? null"))
        self.assertEqual(self.apply_cutshort(apply_btn("Apply on company site")).status, "skipped_external")
        self.assertEqual(
            self.apply_cutshort('<button>Not Interested</button><button onclick="this.innerText=\'Applied\'">Interested</button>').status,
            "applied",
        )
        self.assertEqual(self.apply_cutshort('<span class="applied-badge">Already Applied</span>').status, "already_applied_on_site")
        self.assertEqual(self.apply_cutshort("<h1>Forbidden</h1>", status=403).status, "blocked")
        with self.assertRaises(SessionExpiredError):
            self.apply_cutshort(apply_btn("Sign in to Apply"), dry_run=True)

    def test_ai_limit_and_unknown_question_leave_modal_unsubmitted(self) -> None:
        limited_solver = MagicMock()
        limited_solver.solve.side_effect = AiLimitError("Gemini API limit reached")
        res = self.apply_cutshort(apply_btn("Apply Now", OPEN_MODAL) + chat_modal("Expected CTC?"), solver=limited_solver)
        self.assertEqual(res.status, "ai_limit")
        self.assertIsNone(self.page.evaluate("window.submits ?? null"))

        unknown_solver = MagicMock()
        unknown_solver.solve.return_value = ResolutionResult(None, "unknown", 0.0)
        res2 = self.apply_cutshort(apply_btn("Apply Now", OPEN_MODAL) + chat_modal("Why do you like this CEO?"), solver=unknown_solver)
        self.assertEqual(res2.status, "skipped_unknown_question")
        self.assertIsNone(self.page.evaluate("window.submits ?? null"))

    def test_check_job_extracts_skills_and_description(self) -> None:
        jd = "Build low-latency React and Node.js dashboards for Indian fintech teams at scale. " * 4
        self.serve(
            f'<div class="skill-chips"><span>React</span><span>Node.js</span></div>'
            f'<div id="job-description">{jd}</div>'
            f'{apply_btn("Apply Now")}'
        )
        outcome = self.portal.check_job(self.page, JOB)
        self.assertEqual(outcome.status, "ready")
        self.assertTrue(outcome.description.startswith("Key Skills: React, Node.js\n"))
        self.assertIn("fintech", outcome.description)


class TestCutshortSessionAndHybridDiscovery(CutshortBrowserTestCase):
    def test_verify_session_logged_in_logged_out_and_blocked(self) -> None:
        self.serve("<div>Matched Cutshort Jobs</div>", title="Cutshort Jobs")
        self.assertTrue(self.portal.verify_session(self.page))

        self.page.unroute("**/*")
        self.page.route(
            "**/*",
            lambda r: r.fulfill(content_type="text/html", body="<script>location='/login'</script>")
            if "/user/" in r.request.url
            else r.fulfill(content_type="text/html", body="<title>Login</title>"),
        )
        self.assertFalse(self.portal.verify_session(self.page))

        self.page.unroute("**/*")
        self.serve('<iframe src="https://challenges.cloudflare.com/turnstile"></iframe>', title="Just a moment...")
        with self.assertRaises(SiteBlockedError):
            self.portal.verify_session(self.page)

    def test_refresh_profile_returns_false_cleanly(self) -> None:
        self.assertFalse(self.portal.refresh_profile(self.page, dry_run=True))
        self.assertFalse(self.portal.refresh_profile(self.page, dry_run=False))

    def test_hybrid_collect_jobs_combines_curated_and_search_without_duplicates(self) -> None:
        def card(
            jid: str,
            title: str,
            company: str,
            loc: str,
            skills: list[str],
            *,
            posted: str = "",
            applied: bool = False,
        ) -> str:
            skill_html = "".join(f"<span>{s}</span>" for s in skills)
            posted_html = f'<span class="posted-on">{posted}</span>' if posted else ""
            applied_html = '<span class="applied-badge">Applied</span>' if applied else ""
            return (
                f'<div class="job-card" data-job-id="{jid}">'
                f'<div class="job-title"><a href="/job/Role-{jid}">{title}</a></div>'
                f'<div class="company-name">{company}</div>'
                f'<div class="job-location">{loc}</div>'
                f'<div class="job-experience">3-6 Years</div>'
                f'{posted_html}{applied_html}'
                f'<div class="skills">{skill_html}</div>'
                f'<div class="job-description">Frontend engineering role</div></div>'
            )

        extra_curated = card("c303aB", "Frontend Architect", "Groww", "Bangalore", ["React"]).replace('"', "&quot;")
        curated_html = (
            card("c101aB", "Senior React Dev", "Razorpay", "Bangalore", ["React", "TypeScript"])
            + card("c102aB", "Java Architect", "Oracle", "Bangalore", ["Java"])
            + card("c103aB", "React Dev", "Swiggy", "Mumbai", ["React"])
            + card("c104aB", "Old React Dev", "Cred", "Bengaluru", ["React"], posted="12 days ago")
            + card("c105aB", "Already Applied Dev", "PhonePe", "Bengaluru", ["React"], applied=True)
            + f'<button onclick="document.body.insertAdjacentHTML(\'beforeend\', this.dataset.more);this.disabled=true" data-more="{extra_curated}">Load more</button>'
        )
        # Search page contains duplicate c101aB plus net-new s202xY.
        search_html = (
            card("c101aB", "Senior React Dev", "Razorpay", "Bengaluru", ["React"])
            + card("s202xY", "React UI Engineer", "Zerodha", "Bengaluru", ["React"], posted="1 day ago")
        )

        def route_cutshort(route) -> None:
            url = route.request.url
            if "/user/jobs" in url:
                route.fulfill(status=200, content_type="text/html", body=curated_html)
            elif "/jobs/react-developer-jobs-in-bengaluru" in url:
                route.fulfill(status=200, content_type="text/html", body=search_html)
            else:
                route.fulfill(status=200, content_type="text/html", body="<title>Empty</title>")

        self.page.route("**/*", route_cutshort)
        cfg = SearchConfig(
            queries=("React Developer",),
            locations=("Bengaluru",),
            experience_years=4,
            freshness_value=3,
            freshness_unit="days",
            freshness_days=3,
            max_pages_per_query=2,
        )
        jobs = self.portal.collect_jobs(self.page, cfg)
        self.assertEqual([j.job_id for j in jobs], ["cutshort:c101aB", "cutshort:c303aB", "cutshort:s202xY"])
        self.assertEqual([j.company for j in jobs], ["Razorpay", "Groww", "Zerodha"])
        self.assertTrue(all(j.platform == "cutshort" for j in jobs))

    def test_end_to_end_naukri_and_cutshort_run_with_deduplication(self) -> None:
        """Runs AutomationRunner across Naukri and real CutshortPortal using mock Cutshort pages."""
        with tempfile.TemporaryDirectory() as folder:
            tracker = JobTracker(Path(folder) / "applied_jobs.json")
            naukri_jobs = [JobListing("900", "Frontend Engineer", "Razorpay Pvt Ltd", "", "", "https://www.naukri.com/j-900", "Frontend")]
            cutshort_pages = {
                "/user/jobs": (
                    '<title>Cutshort Jobs</title>'
                    '<div class="job-card" data-job-id="ab12CD34">'
                    '<div class="job-title"><a href="/job/Frontend-Engineer-ab12CD34">Frontend Engineer (Remote)</a></div>'
                    '<div class="company-name">Razorpay</div><div class="job-location">Bengaluru</div>'
                    '<div class="skills"><span>React</span></div></div>'
                    '<div class="job-card" data-job-id="ef56GH78">'
                    '<div class="job-title"><a href="/job/React-Engineer-ef56GH78">React Engineer</a></div>'
                    '<div class="company-name">Meesho</div><div class="job-location">Bengaluru</div>'
                    '<div class="skills"><span>React</span></div></div>'
                ),
                "/jobs/react-jobs-in-bengaluru": "<title>Search</title>",
                "/job/React-Engineer-ef56GH78": f'<title>Job</title>{apply_btn("Apply Now", "this.innerText=\'Applied\'")}',
            }

            def route_cutshort(route) -> None:
                url = route.request.url
                for path, body in cutshort_pages.items():
                    if path in url:
                        route.fulfill(status=200, content_type="text/html", body=body)
                        return
                route.fulfill(status=200, content_type="text/html", body="<title>Other</title>")

            self.page.route("**/*", route_cutshort)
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
                    ENABLED_PORTALS=["naukri", "cutshort"],
                    ENABLE_PROFILE_REFRESH=False,
                    RESUME_MATCH_FILTER_ENABLED=False,
                    MIN_DELAY_SECONDS=0.0,
                    MAX_DELAY_SECONDS=0.0,
                    SEARCH_QUERIES=["Frontend", "React"],
                    TARGET_LOCATIONS=["Bengaluru"],
                    GMAIL_ADDRESS="",
                ),
            ):
                automation.run_here(dry_run=False)

            self.assertIsNone(automation.error)
            self.assertEqual(tracker.get_job("900")["status"], "applied")
            self.assertEqual(tracker.get_job("cutshort:ab12CD34")["status"], "skipped_cross_portal_duplicate")
            self.assertEqual(tracker.get_job("cutshort:ef56GH78")["status"], "applied")
            self.assertEqual(tracker.get_today_cap_usage("naukri"), 1)
            self.assertEqual(tracker.get_today_cap_usage("cutshort"), 1)


if __name__ == "__main__":
    unittest.main()
