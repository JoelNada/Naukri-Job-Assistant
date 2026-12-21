"""Tests for the Instahyre.com curated-feed portal adapter using real headless Chromium."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import config
from core import runner
from core.browser import SessionExpiredError, SiteBlockedError
from core.portals import instahyre
from core.portals.base import ApplyOutcome, JobListing, SearchConfig
from core.portals.instahyre import (
    InstahyrePortal,
    _is_apply_api_success,
    extract_job_id_from_url,
    matches_location_filter,
    matches_query_filter,
)
from core.portals.registry import get_portal, is_implemented_portal, list_portal_catalog
from core.questionnaire import AiLimitError, ResolutionResult
from core.tracker import JobTracker
from tests.test_browser_flows import BrowserTestCase

JOB_ID = "312450"
JOB = JobListing(
    f"instahyre:{JOB_ID}",
    "Senior Frontend Engineer",
    "Razorpay",
    "Bengaluru",
    "4-7 Years",
    f"https://www.instahyre.com/job-{JOB_ID}-senior-frontend-engineer-at-razorpay/",
    "React Developer",
    platform="instahyre",
    external_job_id=JOB_ID,
)
OPEN_MODAL = "document.getElementById('m').style.display='block'"
RADIOS = "<input type=radio name=q id=y><label for=y>Yes</label><input type=radio name=q id=n><label for=n>No</label>"


def apply_btn(label: str = "Apply", onclick: str = "") -> str:
    return f'<button id="apply-button" onclick="window.clicks=(window.clicks||0)+1;{onclick}">{label}</button>'


def question_modal(question: str, on_submit: str = "") -> str:
    return (
        f'<div class="apply-modal" id="m" style="display:none">'
        f'<p class="question-title">{question}</p>{RADIOS}'
        f'<button onclick="window.submits=(window.submits||0)+1;{on_submit}">Submit</button></div>'
    )


def confirm_modal(on_confirm: str = "") -> str:
    return (
        f'<div class="apply-modal" id="m" style="display:none">'
        f'<p>Confirm your application to Razorpay?</p>'
        f'<button onclick="window.confirms=(window.confirms||0)+1;{on_confirm}">Confirm</button></div>'
    )


class TestInstahyreHelpers(unittest.TestCase):
    def test_extract_job_id_from_url_variants(self) -> None:
        self.assertEqual(extract_job_id_from_url(JOB.url), JOB_ID)
        self.assertEqual(extract_job_id_from_url("https://www.instahyre.com/candidate/opportunities/?job_id=445566"), "445566")
        self.assertEqual(extract_job_id_from_url("https://www.instahyre.com/candidate/opportunities/112233/"), "112233")
        self.assertEqual(extract_job_id_from_url("https://www.instahyre.com/candidate/opportunities/#job-778899"), "778899")
        self.assertEqual(extract_job_id_from_url("https://www.instahyre.com/about/"), "")

    def test_matches_location_filter_with_aliases(self) -> None:
        self.assertTrue(matches_location_filter("Bangalore", ("Bengaluru",)))
        self.assertTrue(matches_location_filter("Gurgaon, Haryana", ("Gurugram",)))
        self.assertTrue(matches_location_filter("Work From Home", ("Remote",)))
        self.assertTrue(matches_location_filter("Pan India", ("Hyderabad",)))
        self.assertTrue(matches_location_filter("", ("Hyderabad",)))
        self.assertTrue(matches_location_filter("Pune", ()))
        self.assertFalse(matches_location_filter("Mumbai", ("Hyderabad", "Bengaluru")))

    def test_matches_query_filter_for_curated_feed(self) -> None:
        self.assertEqual(matches_query_filter("Senior UI Engineer", ("React", "TypeScript"), "", ("React Developer",)), "React Developer")
        self.assertIsNone(matches_query_filter("Java Backend Engineer", ("Java", "Spring"), "", ("React Developer",)))
        self.assertEqual(matches_query_filter("Senior Fullstack Engineer", (), "", ("Full Stack Developer",)), "Full Stack Developer")
        self.assertIsNone(matches_query_filter("Full-time Java Developer", ("Java",), "", ("Full Stack Developer",)))
        self.assertEqual(matches_query_filter("Senior Software Engineer", (), "", ("Software Engineer",)), "Software Engineer")
        self.assertIsNone(matches_query_filter("Technical Recruiter", (), "", ("Software Engineer",)))
        self.assertEqual(matches_query_filter("Any Curated Role", (), "", ()), "Instahyre feed")

    def test_apply_api_success_matcher(self) -> None:
        self.assertTrue(_is_apply_api_success("https://www.instahyre.com/api/v1/candidate_opportunity/312450/apply", "POST", 200))
        self.assertTrue(_is_apply_api_success("https://www.instahyre.com/api/v1/express_interest", "PUT", 201))
        self.assertFalse(_is_apply_api_success("https://www.instahyre.com/api/v1/candidate_opportunity/312450/apply", "GET", 200))
        self.assertFalse(_is_apply_api_success("https://www.instahyre.com/api/v1/candidate_opportunity/not_interested", "POST", 200))
        self.assertFalse(_is_apply_api_success("https://www.instahyre.com/api/v1/candidate_opportunity/312450/apply", "POST", 400))

    def test_instahyre_is_registered_by_default_in_catalog_order(self) -> None:
        self.assertTrue(is_implemented_portal("instahyre"))
        portal = get_portal("instahyre")
        self.assertEqual(portal.capabilities.id, "instahyre")
        self.assertEqual(portal.capabilities.discovery_mode, "feed")
        self.assertEqual(portal.capabilities.login_mode, "playwright")
        self.assertFalse(portal.capabilities.supports_profile_refresh)
        self.assertEqual(portal.capabilities.default_daily_cap, 15)
        self.assertEqual([item["id"] for item in list_portal_catalog()][:5], ["naukri", "foundit", "instahyre", "cutshort", "indeed"])


class InstahyreBrowserTestCase(BrowserTestCase):
    def setUp(self) -> None:
        super().setUp()
        patcher = patch.object(instahyre, "human_delay", lambda *_a: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.portal = InstahyrePortal()

    def apply_instahyre(self, body: str, *, dry_run: bool = False, status: int = 200, solver=None) -> ApplyOutcome:
        self.serve(body, status)
        if solver is None:
            solver = MagicMock()
            solver.solve.return_value = ResolutionResult("Yes", "llm", 90.0)
        return self.portal.apply_to_job(self.page, JOB, solver, dry_run=dry_run)


class TestInstahyreApplyFlows(InstahyreBrowserTestCase):
    def test_instant_apply_confirmed_by_button_text(self) -> None:
        outcome = self.apply_instahyre(apply_btn("Apply", "this.innerText='Applied'"))
        self.assertEqual(outcome.status, "applied")

    def test_instant_apply_confirmed_by_post_api(self) -> None:
        trigger = "fetch('/api/v1/candidate_opportunity/312450/apply', {method:'POST'})"
        html = f"<html><title>Job</title><body>{apply_btn('Apply', trigger)}</body></html>"

        def respond(route) -> None:
            if "/candidate_opportunity/" in route.request.url:
                route.fulfill(status=200, content_type="application/json", body='{"status":"applied"}')
            else:
                route.fulfill(status=200, content_type="text/html", body=html)

        self.page.route("**/*", respond)
        with patch.object(instahyre, "human_delay", lambda *_a: self.page.wait_for_timeout(250)):
            outcome = self.portal.apply_to_job(self.page, JOB, MagicMock())
        self.assertEqual(outcome.status, "applied")

    def test_confirmation_modal_clicks_confirm_and_succeeds(self) -> None:
        done = "document.body.innerHTML='<div>Thank you for applying to Razorpay</div>'"
        outcome = self.apply_instahyre(apply_btn("Apply", OPEN_MODAL) + confirm_modal(done))
        self.assertEqual(outcome.status, "applied")
        self.assertEqual(self.page.evaluate("window.confirms"), 1)

    def test_screening_modal_submits_and_confirms(self) -> None:
        done = "document.body.innerHTML='<div>You have successfully applied</div>'"
        outcome = self.apply_instahyre(apply_btn("Apply", OPEN_MODAL) + question_modal("Do you know React?", done))
        self.assertEqual(outcome.status, "applied")

    def test_unconfirmed_pages_never_report_applied(self) -> None:
        late = "setTimeout(() => document.body.insertAdjacentHTML('beforeend', `{}`), 40)"
        pages = {
            "nothing happens": apply_btn("Apply"),
            "error toast": apply_btn("Apply", "this.innerText='Something went wrong'"),
            "button disabled only": apply_btn("Apply", "this.disabled=true"),
            "similar job applied": apply_btn("Apply", late.format("<aside><span>Applied</span></aside>")),
            "question asking applied": apply_btn("Apply", OPEN_MODAL) + question_modal("Have you applied here before?"),
            "modal closes without confirmation": apply_btn("Apply", OPEN_MODAL) + confirm_modal("this.parentNode.remove()"),
        }
        with patch.object(instahyre, "human_delay", lambda *_a: self.page.wait_for_timeout(60)):
            for name, body in pages.items():
                with self.subTest(name):
                    outcome = self.apply_instahyre(body)
                    self.assertEqual(outcome.status, "unconfirmed", outcome)
                    self.page.unroute("**/*")

    def test_on_submit_failure_prevents_click(self) -> None:
        self.serve(apply_btn("Apply", "this.innerText='Applied'"))
        failing = MagicMock(side_effect=OSError("disk full"))
        outcome = self.portal.apply_to_job(self.page, JOB, MagicMock(), on_submit=failing)
        self.assertEqual(outcome.status, "failed")
        self.assertIsNone(self.page.evaluate("window.clicks ?? null"))

    def test_dry_run_external_interested_already_applied_blocked_and_login(self) -> None:
        self.assertEqual(self.apply_instahyre(apply_btn("Apply"), dry_run=True).status, "dry_run")
        self.assertIsNone(self.page.evaluate("window.clicks ?? null"))
        self.assertEqual(self.apply_instahyre(apply_btn("Apply on company site")).status, "skipped_external")
        # Skips 'Not Interested' and finds 'Interested'
        self.assertEqual(
            self.apply_instahyre('<button>Not Interested</button><button onclick="this.innerText=\'Applied\'">Interested</button>').status,
            "applied",
        )
        self.assertEqual(self.apply_instahyre('<span class="applied-badge">Already Applied</span>').status, "already_applied_on_site")
        self.assertEqual(self.apply_instahyre("<h1>Forbidden</h1>", status=403).status, "blocked")
        with self.assertRaises(SessionExpiredError):
            self.apply_instahyre(apply_btn("Login to Apply"), dry_run=True)

    def test_ai_limit_and_unknown_question_leave_modal_unsubmitted(self) -> None:
        limited_solver = MagicMock()
        limited_solver.solve.side_effect = AiLimitError("Gemini API limit reached")
        res = self.apply_instahyre(apply_btn("Apply", OPEN_MODAL) + question_modal("Notice period?"), solver=limited_solver)
        self.assertEqual(res.status, "ai_limit")
        self.assertIsNone(self.page.evaluate("window.submits ?? null"))

        unknown_solver = MagicMock()
        unknown_solver.solve.return_value = ResolutionResult(None, "unknown", 0.0)
        res2 = self.apply_instahyre(apply_btn("Apply", OPEN_MODAL) + question_modal("Favorite book?"), solver=unknown_solver)
        self.assertEqual(res2.status, "skipped_unknown_question")
        self.assertIsNone(self.page.evaluate("window.submits ?? null"))

    def test_check_job_extracts_skills_and_description(self) -> None:
        jd = "Own our design system, React architecture, and GraphQL web platform end to end. " * 4
        self.serve(
            f'<ul class="skills-section"><li>React</li><li>TypeScript</li></ul>'
            f'<div id="job-description">{jd}</div>'
            f'{apply_btn("Apply")}'
        )
        outcome = self.portal.check_job(self.page, JOB)
        self.assertEqual(outcome.status, "ready")
        self.assertTrue(outcome.description.startswith("Key Skills: React, TypeScript\n"))
        self.assertIn("GraphQL", outcome.description)


class TestInstahyreSessionAndFeed(InstahyreBrowserTestCase):
    def test_verify_session_logged_in_logged_out_redirect_and_blocked(self) -> None:
        self.serve("<div>Candidate Opportunities</div>", title="Instahyre Opportunities")
        self.assertTrue(self.portal.verify_session(self.page))

        self.page.unroute("**/*")
        self.page.route(
            "**/*",
            lambda r: r.fulfill(content_type="text/html", body="<script>location='/login/'</script>")
            if "/candidate/" in r.request.url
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

    def test_collect_jobs_filters_feed_and_paginates_with_load_more(self) -> None:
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
            skill_html = "".join(f"<li>{s}</li>" for s in skills)
            posted_html = f'<span class="posted-date">{posted}</span>' if posted else ""
            applied_html = '<span class="applied-badge">Applied</span>' if applied else ""
            comp_html = f'<div class="company-name">{company}</div>' if company else ""
            return (
                f'<div class="employer-block" data-opportunity-id="{jid}">'
                f'{comp_html}'
                f'<a class="employer-job-name" href="/job-{jid}-role/">{title}</a>'
                f'<div class="job-locations">{loc}</div>'
                f'<div class="job-experience">3-6 Years</div>'
                f'{posted_html}{applied_html}'
                f'<ul class="tags">{skill_html}</ul>'
                f'<div class="job-description">Build modern web apps</div></div>'
            )

        extra_card = card("405", "Zerodha - Staff Frontend Engineer", "", "Bangalore", ["React", "TypeScript"]).replace('"', "&quot;")
        page1 = (
            card("401", "Senior Frontend Engineer", "Razorpay", "Bangalore", ["React", "Redux"])
            + card("402", "Java Microservices Lead", "Oracle", "Bangalore", ["Java", "Spring"])
            + card("403", "React Native Engineer", "Swiggy", "Mumbai", ["React"])
            + card("404", "Old React Role", "Cred", "Bengaluru", ["React"], posted="10 days ago")
            + card("406", "Already Done React Role", "Groww", "Bengaluru", ["React"], applied=True)
            + f'<button onclick="document.body.insertAdjacentHTML(\'beforeend\', this.dataset.more);this.disabled=true" data-more="{extra_card}">Load more</button>'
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
        self.assertEqual([j.job_id for j in jobs], ["instahyre:401", "instahyre:405"])
        self.assertEqual(jobs[0].company, "Razorpay")
        self.assertEqual(jobs[1].company, "Zerodha")
        self.assertEqual(jobs[1].title, "Staff Frontend Engineer")
        self.assertEqual(jobs[0].platform, "instahyre")
        self.assertEqual(jobs[0].query, "React Developer")

    def test_end_to_end_naukri_and_instahyre_run_with_deduplication(self) -> None:
        """Runs AutomationRunner across Naukri and real InstahyrePortal using mock Instahyre pages."""
        with tempfile.TemporaryDirectory() as folder:
            tracker = JobTracker(Path(folder) / "applied_jobs.json")
            naukri_jobs = [JobListing("900", "Frontend Engineer", "Razorpay Pvt Ltd", "", "", "https://www.naukri.com/j-900", "Frontend")]
            instahyre_pages = {
                "/candidate/opportunities/": (
                    '<title>Opportunities</title>'
                    '<div class="employer-block" data-opportunity-id="801">'
                    '<div class="company-name">Razorpay</div>'
                    '<a class="employer-job-name" href="/job-801-frontend-engineer-at-razorpay/">Frontend Engineer (Remote)</a>'
                    '<div class="job-locations">Bengaluru</div>'
                    '<ul class="tags"><li>React</li></ul></div>'
                    '<div class="employer-block" data-opportunity-id="802">'
                    '<div class="company-name">Postman</div>'
                    '<a class="employer-job-name" href="/job-802-react-engineer-at-postman/">React Engineer</a>'
                    '<div class="job-locations">Bangalore</div>'
                    '<ul class="tags"><li>React</li></ul></div>'
                ),
                "/job-802-react-engineer-at-postman/": f'<title>Job</title>{apply_btn("Apply", "this.innerText=\'Applied\'")}',
            }

            def route_instahyre(route) -> None:
                url = route.request.url
                for path, body in instahyre_pages.items():
                    if path in url:
                        route.fulfill(status=200, content_type="text/html", body=body)
                        return
                route.fulfill(status=200, content_type="text/html", body="<title>Other</title>")

            self.page.route("**/*", route_instahyre)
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
                    ENABLED_PORTALS=["naukri", "instahyre"],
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
            self.assertEqual(tracker.get_job("instahyre:801")["status"], "skipped_cross_portal_duplicate")
            self.assertEqual(tracker.get_job("instahyre:802")["status"], "applied")
            self.assertEqual(tracker.get_today_cap_usage("naukri"), 1)
            self.assertEqual(tracker.get_today_cap_usage("instahyre"), 1)


if __name__ == "__main__":
    unittest.main()
