"""Which jobs a run opens, scores and applies to, and in what order. Uses real pages from the stand-in for Naukri."""

from __future__ import annotations

import json
import re
import time
import unittest
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import config
from core import browser, resume_matcher, runner
from core.job_scraper import JobListing
from core.tracker import JobTracker
from tests import fake_naukri

RESUME = "Python Django SQL developer"
NOISE = "We are hiring for our office and you will join a friendly group of people. " * 2


def job(number: int, *skills: str) -> JobListing:
    return JobListing(str(number), f"Dev {number}", "Acme", "", "", f"https://www.naukri.com/job-{number}", "q", skills=skills)


class TestRunOrder(unittest.TestCase):
    def setUp(self) -> None:
        config.ensure_runtime_dirs()
        for path in (config.APPLIED_JOBS_FILE, config.DATA_DIR / "received.txt"):
            path.unlink(missing_ok=True)
            self.addCleanup(path.unlink, missing_ok=True)
        self.opened: list[str] = []
        self.ai = MagicMock()
        self.scores = {1: 20, 2: 60, 3: 95}
        self.ai.models.generate_content.side_effect = self.reply
        self.resume = RESUME

    def reply(self, *, contents: str, **_kwargs) -> SimpleNamespace:
        numbers = re.findall(r"^Title: Dev (\d+)$", contents, re.MULTILINE)
        return SimpleNamespace(text=json.dumps([{"job": n, "score": self.scores[int(number)], "reason": "why"} for n, number in enumerate(numbers, 1)]))

    def respond(self, route) -> None:
        name = route.request.url.rsplit("/", 1)[-1]
        if name.startswith("job-"):
            self.opened.append(name[4:])
        fake_naukri.respond(route)

    def run_once(self, jobs: list[JobListing], *, dry_run: bool = False, cap: int = 10, match: bool = True) -> runner.AutomationRunner:
        self.opened.clear()
        automation = runner.AutomationRunner(JobTracker())
        with (
            fake_naukri.connected(handler=self.respond),
            patch.object(runner, "collect_jobs", return_value=jobs),
            patch.object(runner, "extract_resume_text", side_effect=lambda _path: self.resume),
            patch.object(runner, "CHECK_DELAY", (0, 0)),
            patch.object(browser, "pause", lambda _seconds: automation._page.wait_for_timeout(150)),
            patch.object(resume_matcher, "create_genai_client", return_value=self.ai),
            patch.multiple(config, SEARCH_QUERIES=["Dev"], RESUME_MATCH_FILTER_ENABLED=match, RESUME_MATCH_THRESHOLD=50, GEMINI_API_KEY="test", DAILY_CAP=cap),  # pragma: allowlist secret
        ):
            automation.run_here(dry_run)
        self.assertIsNone(automation.error)
        return automation

    def statuses(self) -> dict[str, str]:
        return {job_id: record["status"] for job_id, record in JobTracker().data["jobs"].items()}

    def test_the_best_match_is_applied_to_first(self) -> None:
        self.run_once([job(1), job(2), job(3)])
        self.assertEqual(fake_naukri.received(), ["3", "2"])
        self.assertEqual(self.statuses(), {"1": "skipped_low_match", "2": "applied", "3": "applied"})
        self.assertEqual(self.ai.models.generate_content.call_count, 1, "three jobs should share one request")

    def test_the_daily_limit_goes_to_the_best_match(self) -> None:
        self.run_once([job(1), job(2), job(3)], cap=1)
        self.assertEqual(fake_naukri.received(), ["3"])

    def test_a_low_match_is_not_opened_or_scored_again(self) -> None:
        self.run_once([job(1)])
        automation = self.run_once([job(1)])
        self.assertEqual(self.opened, [])
        self.assertEqual(self.ai.models.generate_content.call_count, 1)
        self.assertTrue(any("already checked" in event["text"] for event in automation.activity))

    def test_a_new_resume_is_compared_again(self) -> None:
        self.run_once([job(1)])
        self.resume = "Python Django SQL developer, now with React"
        self.scores[1] = 80
        self.run_once([job(1)])
        self.assertEqual(fake_naukri.received(), ["1"])

    def test_a_good_match_left_over_from_yesterday_is_not_scored_again(self) -> None:
        self.run_once([job(2), job(3)], cap=1)
        self.run_once([job(2), job(3)])
        self.assertEqual(fake_naukri.received(), ["3", "2"])
        self.assertEqual(self.ai.models.generate_content.call_count, 1)

    def test_without_the_match_filter_the_search_results_decide_the_order(self) -> None:
        jobs = [job(1, "Java", "Spring", "Oracle"), job(2, "Excel", "Sales", "Tally"), job(3, "Python", "Django", "SQL")]
        self.run_once(jobs, match=False, cap=1)
        self.assertEqual(fake_naukri.received(), ["3"])
        self.assertEqual(self.opened[0], "3")
        self.ai.models.generate_content.assert_not_called()

    def test_a_dry_run_opens_each_job_once_and_sends_nothing(self) -> None:
        self.run_once([job(1), job(2), job(3)], dry_run=True)
        self.assertEqual(sorted(self.opened), ["1", "2", "3"])
        self.assertEqual(fake_naukri.received(), [])
        self.assertEqual(self.statuses(), {"1": "skipped_low_match", "2": "dry_run", "3": "dry_run"})

    def test_a_used_up_key_leaves_the_rest_for_the_user_without_opening_them(self) -> None:
        self.ai.models.generate_content.side_effect = RuntimeError("429 RESOURCE_EXHAUSTED GenerateRequestsPerDay")
        self.run_once([job(n) for n in range(1, 8)])
        self.assertEqual(len(self.opened), resume_matcher.BATCH_SIZE)
        self.assertEqual(set(self.statuses().values()), {"ai_limit"})
        self.assertEqual(len(self.statuses()), 7)
        self.assertEqual(fake_naukri.received(), [])

    def test_only_the_most_promising_jobs_are_checked(self) -> None:
        with patch.multiple(runner, FEWEST_CHECKS=1, CHECKS_PER_APPLICATION=1):
            self.run_once([job(1, "Java", "Spring", "Oracle"), job(3, "Python", "Django", "SQL")], cap=1, dry_run=True)
        self.assertEqual(self.opened, ["3"])
        self.assertNotIn("1", self.statuses(), "a job that was not checked must stay available for the next run")


class TestProfileRefreshIsReported(unittest.TestCase):
    def setUp(self) -> None:
        config.ensure_runtime_dirs()
        config.APPLIED_JOBS_FILE.unlink(missing_ok=True)
        self.addCleanup(config.APPLIED_JOBS_FILE.unlink, missing_ok=True)

    def run_with(self, dry_run: bool = False, **refresh) -> list[str]:
        automation = runner.AutomationRunner(JobTracker())
        with fake_naukri.connected(), patch.object(runner, "collect_jobs", return_value=[]), patch.object(runner, "refresh_profile", **refresh):
            automation.run_here(dry_run, refresh=True)
        self.assertIsNone(automation.error, "a failed refresh must not end the run")
        return [event["text"] for event in automation.activity if event["kind"] == "error"]

    def test_failures_are_shown_and_remembered(self) -> None:
        self.assertEqual(self.run_with(return_value=True), [])
        worked = JobTracker().get_refresh()
        self.assertTrue(worked["ok"])
        for failure in ({"return_value": False}, {"side_effect": RuntimeError("boom")}):
            self.assertIn("could not be refreshed", self.run_with(**failure)[0])
            now = JobTracker().get_refresh()
            self.assertFalse(now["ok"])
            self.assertEqual(now["last_success"], worked["last_success"])

    def test_a_dry_run_is_not_remembered_as_a_refresh(self) -> None:
        self.run_with(dry_run=True, return_value=True)
        self.assertEqual(JobTracker().get_refresh(), {})


class TestLogin(unittest.TestCase):
    def test_login_is_recorded_while_keeping_window_open(self) -> None:
        def respond(route) -> None:
            wait = "<script>setTimeout(() => location = '/mnjuser/homepage', 700)</script>"
            route.fulfill(content_type="text/html", body=wait if "nlogin" in route.request.url else "<title>Home</title>")

        config.ensure_runtime_dirs()
        automation = runner.AutomationRunner(JobTracker())
        with fake_naukri.connected(handler=respond):
            automation.open_login()
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline and not JobTracker().get_session().get("logged_in"):
                time.sleep(0.1)
            still_open = automation._thread.is_alive()
            automation.stop()
            automation._thread.join(20)
        self.assertTrue(JobTracker().get_session().get("logged_in"), "sign-in was never noticed")
        self.assertTrue(still_open, "login browser should stay open until stopped or automation starts")


if __name__ == "__main__":
    unittest.main()
