"""Runs the real browser code against mock Naukri pages. Nothing leaves this machine."""

from __future__ import annotations

import subprocess
import unittest
from unittest.mock import MagicMock, patch

from playwright.sync_api import sync_playwright

import config
import main
from core import applier, background, browser, job_scraper, profile_refresher, runner
from core.applier import ApplyOutcome, _is_save_apply_success, safe_apply_to_job
from core.browser import SessionExpiredError, SiteBlockedError
from core.job_scraper import JobListing
from core.questionnaire import AiLimitError, ResolutionResult
from core.tracker import JobTracker

JOB_ID = "100000000001"
JOB = JobListing(JOB_ID, "Dev", "Acme", "", "", f"https://www.naukri.com/job-listings-dev-{JOB_ID}", "q")
OPEN_DRAWER = "document.getElementById('d').style.display='block'"
RADIOS = "<input type=radio name=a id=y><label for=y>Yes</label><input type=radio name=a id=n><label for=n>No</label>"


def button(label: str, onclick: str = "") -> str:
    return f'<button id="apply-button" onclick="window.clicks=(window.clicks||0)+1;{onclick}">{label}</button>'


def drawer(question: str, on_save: str = "") -> str:
    return (
        f'<div class="chatbot_Drawer" id="d" style="display:none"><div class="botMsg"><span class="msg">{question}</span></div>'
        f'{RADIOS}<button onclick="window.saves=(window.saves||0)+1;{on_save}">Save</button></div>'
    )


class BrowserTestCase(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.pw = sync_playwright().start()
        cls.browser = cls.pw.chromium.launch(executable_path=browser.find_local_browser_executable(), headless=True)

    @classmethod
    def tearDownClass(cls) -> None:
        cls.browser.close()
        cls.pw.stop()

    def setUp(self) -> None:
        for module in (applier, job_scraper, profile_refresher):
            patcher = patch.object(module, "human_delay", lambda *_a: None)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.page = self.browser.new_page()
        self.page.set_default_timeout(3_000)
        self.addCleanup(self.page.close)

    def serve(self, body: str, status: int = 200, title: str = "Job") -> None:
        html = f"<html><title>{title}</title><body>{body}</body></html>"
        self.page.route("**/*", lambda route: route.fulfill(status=status, content_type="text/html", body=html))

    def apply(self, body: str, *, dry_run: bool = False, status: int = 200) -> ApplyOutcome:
        self.serve(body, status)
        solver = MagicMock()
        solver.solve.return_value = ResolutionResult("Yes", "llm", 90.0)
        return safe_apply_to_job(self.page, JOB, solver, dry_run=dry_run)


class TestApply(BrowserTestCase):
    def test_instant_apply(self) -> None:
        self.assertEqual(self.apply(button("Apply", "this.innerText='Applied'")).status, "applied")

    def test_questionnaire(self) -> None:
        done = "document.body.innerHTML='You have successfully applied to Dev'"
        result = self.apply(button("Apply", OPEN_DRAWER) + drawer("Do you know Python?", done))
        self.assertEqual(result.status, "applied")

    def test_question_mentioning_applied_is_not_success(self) -> None:
        for question in (
            "Have you applied to this company in the last 6 months?",
            "Successfully applied here before?",
            "Have you worked at Applied Materials?",
        ):
            with self.subTest(question=question):
                result = self.apply(button("Apply", OPEN_DRAWER) + drawer(question))
                self.assertEqual(result.status, "unconfirmed")
                self.assertGreaterEqual(self.page.evaluate("window.saves"), 1)

    def test_applied_label_on_another_job_is_not_success(self) -> None:
        result = self.apply(button("Apply") + "<aside><button>Applied</button></aside>")
        self.assertEqual(result.status, "unconfirmed")

    def test_pages_that_do_not_confirm_are_never_applied(self) -> None:
        late = "setTimeout(() => document.body.insertAdjacentHTML('beforeend', `{}`), 50)"
        pages = {
            "nothing happens": button("Apply"),
            "error message": button("Apply", "this.innerText='Something went wrong, try again'"),
            "button only turns grey": button("Apply", "this.disabled=true"),
            "similar job, loaded late": button("Apply", late.format("<article><span>Applied</span></article>")),
            "recommended job, loaded late": button("Apply", late.format("<div class=recommendedJobs><button>Applied</button></div>")),
            "limit reached": button("Apply", "document.body.innerHTML='You have reached your daily apply limit'"),
            "asks whether it was submitted": button("Apply", "document.body.innerHTML='Application submitted already?'"),
            "server refused": button("Apply", f"fetch(`/myapply/saveApply?multiApplyResp={{\\x22{JOB_ID}\\x22:403}}`)"),
            "another job succeeded": button("Apply", "fetch(`/myapply/saveApply?multiApplyResp={\\x2299\\x22:200}`)"),
            "questions close without a result": button("Apply", OPEN_DRAWER) + drawer("Python?", "this.parentNode.remove()"),
        }
        with patch.object(applier, "human_delay", lambda *_a: self.page.wait_for_timeout(80)):
            for name, body in pages.items():
                with self.subTest(name):
                    result = self.apply(body)
                    self.assertEqual(result.status, "unconfirmed", result)
                    self.page.unroute("**/*")

    def test_nothing_is_clicked_if_it_cannot_be_written_down(self) -> None:
        self.serve(button("Apply", "this.innerText='Applied'"))
        failing = MagicMock(side_effect=OSError("disk full"))
        self.assertEqual(safe_apply_to_job(self.page, JOB, MagicMock(), on_submit=failing).status, "failed")
        self.assertIsNone(self.page.evaluate("window.clicks ?? null"))

    def test_half_a_checkbox_answer_is_not_sent(self) -> None:
        boxes = "<input type=checkbox id=p><label for=p>Python</label><input type=checkbox id=j><label for=j>Java</label>"
        self.serve(button("Apply", OPEN_DRAWER) + drawer("Which do you know?").replace(RADIOS, boxes))
        solver = MagicMock()
        solver.solve.return_value = ResolutionResult("Python, Go", "llm", 90.0)
        self.assertEqual(safe_apply_to_job(self.page, JOB, solver).status, "failed")
        self.assertIsNone(self.page.evaluate("window.saves ?? null"))

    def test_a_used_up_ai_key_leaves_the_job_for_the_user(self) -> None:
        self.serve(button("Apply", OPEN_DRAWER) + drawer("Do you know Python?"))
        solver = MagicMock()
        solver.solve.side_effect = AiLimitError("Gemini API limit reached")
        result = safe_apply_to_job(self.page, JOB, solver)
        self.assertEqual(result.status, "ai_limit")
        self.assertIn("Gemini API limit reached", result.reason)
        self.assertIsNone(self.page.evaluate("window.saves ?? null"))

    def test_error_after_click_is_unconfirmed(self) -> None:
        with patch.object(applier, "_extract_current_drawer_question", side_effect=RuntimeError("boom")):
            result = self.apply(button("Apply", OPEN_DRAWER) + drawer("Do you know Python?"))
        self.assertEqual(result.status, "unconfirmed")

    def test_external_and_already_applied(self) -> None:
        self.assertEqual(self.apply(button("Apply on company site")).status, "skipped_external")
        self.assertEqual(self.apply("<span>Applied</span>").status, "already_applied_on_site")

    def test_dry_run_does_not_click(self) -> None:
        self.assertEqual(self.apply(button("Apply"), dry_run=True).status, "dry_run")
        self.assertIsNone(self.page.evaluate("window.clicks ?? null"))

    def test_login_button_stops_the_run(self) -> None:
        with self.assertRaises(SessionExpiredError):
            self.apply(button("Login to apply"), dry_run=True)

    def test_refused_page_is_blocked_not_external(self) -> None:
        self.assertEqual(self.apply("Access Denied", status=403).status, "blocked")

    def test_save_apply_address(self) -> None:
        base = "https://www.naukri.com/myapply/saveApply"
        self.assertTrue(_is_save_apply_success(f'{base}?multiApplyResp={{"{JOB_ID}":200}}', JOB_ID))
        self.assertFalse(_is_save_apply_success(f'{base}?multiApplyResp={{"{JOB_ID}":403}}', JOB_ID))
        self.assertFalse(_is_save_apply_success("https://www.naukri.com/x?next=saveApply", JOB_ID))


class TestSessionAndSearch(BrowserTestCase):
    def test_verify_session(self) -> None:
        self.serve("profile")
        self.assertTrue(browser.verify_session(self.page))
        self.page.unroute("**/*")
        self.page.route(
            "**/*",
            lambda r: r.fulfill(content_type="text/html", body="<script>location='/nlogin/login?URL=/mnjuser/profile'</script>")
            if "/mnjuser/" in r.request.url.split("?")[0]
            else r.fulfill(content_type="text/html", body="login"),
        )
        self.assertFalse(browser.verify_session(self.page))

    def test_refused_pages_raise(self) -> None:
        self.serve("no", status=403)
        with self.assertRaises(SiteBlockedError):
            browser.verify_session(self.page)
        with self.assertRaises(SiteBlockedError):
            job_scraper.collect_jobs(self.page, ["python"], [])

    def test_search_keeps_only_fresh_jobs_and_checks_later_pages(self) -> None:
        def cards(*labels: str) -> str:
            return "".join(
                f'<div class="srp-jobtuple-wrapper" data-job-id="{i}"><a class="title" href="/job-listings-{i}">{i}</a>'
                f'<span class="job-post-day">{i}</span></div>'
                for i in labels
            )

        seen: list[str] = []
        second = cards("1 Day Ago", "Few Hours Ago", "???").replace('"', "&quot;")
        next_link = f'<a onclick="document.body.innerHTML=this.dataset.page" data-page="{second}">Next</a>'

        def respond(route) -> None:
            seen.append(route.request.url.split("/")[-1])
            route.fulfill(content_type="text/html", body=cards("2 Days Ago", "3+ weeks ago") + next_link)

        self.page.route("**/*", respond)
        with patch.multiple(config, FRESHNESS_UNIT="hours", FRESHNESS_VALUE=48, FRESHNESS_DAYS=2, EXPERIENCE_YEARS=4):
            jobs = job_scraper.collect_jobs(self.page, ["python"], ["Pune", "Delhi"], max_pages_per_query=3)
        searches = [url for url in seen if "jobs" in url]
        self.assertEqual(searches, [f"python-jobs-in-{city}?experience=4&jobAge=2" for city in ("pune", "delhi")])
        self.assertEqual([j.job_id for j in jobs], ["1 Day Ago", "Few Hours Ago"])

    def test_profile_refresh_dry_run_changes_nothing(self) -> None:
        self.serve('<div id="lazyResumeHead"><span class="edit" onclick="window.edited=1">edit</span></div>')
        self.assertTrue(profile_refresher.refresh_profile(self.page, dry_run=True))
        self.assertIsNone(self.page.evaluate("window.edited ?? null"))


class TestBrowserLaunch(unittest.TestCase):
    def test_no_debugging_port_and_profile_is_released(self) -> None:
        with browser.open_browser(headless=True) as (_context, page):
            page.goto("chrome://version")
            command_line = page.locator("#command_line").inner_text()
            self.assertIn("--remote-debugging-pipe", command_line)
            self.assertNotIn("--remote-debugging-port", command_line)
            self.assertTrue(browser.is_profile_in_use())
            with self.assertRaises(browser.ProfileInUseError):
                browser.launch_login_browser()
        self.assertFalse(browser.is_profile_in_use())
        self.assertFalse(config.LEGACY_SESSION_FILE.exists())

    def test_login_window_has_no_automation(self) -> None:
        with patch.object(subprocess, "Popen") as popen:
            browser.launch_login_browser()
        self.assertFalse([a for a in popen.call_args.args[0] if "remote-debugging" in a or "automation" in a.lower()])


class TestCommandLineRun(unittest.TestCase):
    """The run loop with the browser mocked out."""

    def run_main(self, statuses: list[str], *args: str) -> tuple[int, int]:
        config.APPLIED_JOBS_FILE.unlink(missing_ok=True)
        jobs = [JobListing(str(i), "Dev", "Acme", "", "", "https://www.naukri.com/x", "q") for i in range(len(statuses))]
        with (
            patch.object(runner, "open_browser") as opened,
            patch.object(background, "has_saved_profile", return_value=True),
            patch.object(main, "has_saved_profile", return_value=True),
            patch.object(runner, "verify_session", return_value=True),
            patch.object(runner, "refresh_profile"),
            patch.object(runner, "collect_jobs", return_value=jobs),
            patch.object(runner, "safe_apply_to_job", side_effect=[ApplyOutcome(s) for s in statuses]) as apply,
            patch.object(main, "setup_logging"),
            patch.multiple(config, DAILY_CAP=2, MIN_DELAY_SECONDS=0, MAX_DELAY_SECONDS=0, RESUME_MATCH_FILTER_ENABLED=False, SEARCH_QUERIES=["Dev"]),
        ):
            opened.return_value.__enter__.return_value = (None, None)
            opened.return_value.__exit__.return_value = False
            return main.main(list(args)), apply.call_count

    def test_unconfirmed_uses_up_the_cap(self) -> None:
        self.assertEqual(self.run_main(["applied", "unconfirmed", "applied"], "--live"), (0, 2))
        self.assertEqual(JobTracker().remaining_daily_quota(2), 0)

    def test_stops_when_blocked_repeatedly(self) -> None:
        self.assertEqual(self.run_main(["blocked", "blocked", "applied"], "--live"), (1, 2))
        self.assertEqual(self.run_main(["blocked", "applied", "blocked"], "--live"), (0, 3))

    def test_dry_run_unless_live_is_requested(self) -> None:
        with patch.object(config, "DRY_RUN", True):
            self.run_main(["dry_run"])
            self.assertEqual(JobTracker().remaining_daily_quota(2), 2)


if __name__ == "__main__":
    unittest.main()
