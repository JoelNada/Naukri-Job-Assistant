"""Tests for the multi-portal adapter layer, cross-portal deduplication, and selector hardening."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from typing import Callable
from unittest.mock import MagicMock, patch

import config
from core import job_scraper, runner
from core.applier import _extract_current_drawer_question, _fill_drawer_answer
from core.browser import SessionExpiredError, SiteBlockedError
from core.insights import build_insights, job_view
from core.portals.base import (
    ApplyOutcome,
    JobListing,
    PortalCapabilities,
    SearchConfig,
    host_matches,
    make_dedupe_key,
    make_job_id,
)
from core.portals.naukri import NaukriPortal
from core.portals.registry import (
    get_portal,
    is_implemented_portal,
    list_portal_catalog,
    portal_display_name,
    register_portal,
    unregister_portal,
)
from core.questionnaire import missing_personal_fact
from core.settings_form import SettingsError, merge_settings, settings_view
from core.tracker import JobTracker
from tests.test_browser_flows import BrowserTestCase


class FakeSecondPortal:
    """In-memory JobPortal stand-in used to verify multi-portal orchestration and fault isolation."""

    def __init__(
        self,
        portal_id: str = "foundit",
        *,
        jobs: list[JobListing] | None = None,
        logged_in: bool = True,
        login_mode: str = "plain_browser",
        apply_status: str = "applied",
        raise_on_collect: Exception | None = None,
    ) -> None:
        self.capabilities = PortalCapabilities(
            id=portal_id,
            display_name=portal_id.capitalize(),
            login_url=f"https://www.{portal_id}.example/login",
            allowed_hosts=(f"{portal_id}.example",),
            discovery_mode="search",
            login_mode="plain_browser" if login_mode == "plain_browser" else "playwright",
            supports_profile_refresh=True,
            default_daily_cap=20,
            default_delay_range=(0.0, 0.0),
            implemented=True,
        )
        self.jobs = jobs or []
        self.logged_in = logged_in
        self.apply_status = apply_status
        self.raise_on_collect = raise_on_collect
        self.refreshed = 0
        self.applied_ids: list[str] = []

    def is_portal_url(self, url: str) -> bool:
        return host_matches(url, self.capabilities.allowed_hosts)

    def is_login_url(self, url: str) -> bool:
        return "/login" in (url or "").lower()

    def is_access_denied(self, page, status: int | None = None) -> bool:
        return status in (403, 429)

    def verify_session(self, page) -> bool:
        return self.logged_in

    def refresh_profile(self, page, *, dry_run: bool = False) -> bool:
        self.refreshed += 1
        return True

    def collect_jobs(self, page, search_cfg: SearchConfig, *, should_stop: Callable[[], bool] = lambda: False) -> list[JobListing]:
        if self.raise_on_collect:
            raise self.raise_on_collect
        return list(self.jobs)

    def check_job(self, page, job: JobListing) -> ApplyOutcome:
        return ApplyOutcome("ready", "Direct apply verified", description="React TypeScript")

    def apply_to_job(
        self,
        page,
        job: JobListing,
        solver,
        *,
        dry_run: bool = False,
        match_score: int | None = None,
        on_submit: Callable[[], None] = lambda: None,
    ) -> ApplyOutcome:
        if dry_run:
            return ApplyOutcome("dry_run", "Dry run ready", match_score=match_score)
        on_submit()
        self.applied_ids.append(job.job_id)
        return ApplyOutcome(self.apply_status, "Applied on fake portal", match_score=match_score)


class TestPortalPrimitives(unittest.TestCase):
    def test_job_id_namespacing_keeps_naukri_legacy_compatible(self) -> None:
        self.assertEqual(make_job_id("naukri", "12345"), "12345")
        self.assertEqual(make_job_id("naukri", "naukri:12345"), "12345")
        self.assertEqual(make_job_id("foundit", "12345"), "foundit:12345")
        self.assertEqual(make_job_id("foundit", "foundit:12345"), "foundit:12345")

        naukri_job = JobListing("12345", "Dev", "Acme", "", "", "https://www.naukri.com/j", "q")
        foundit_job = JobListing("12345", "Dev", "Acme", "", "", "https://www.foundit.in/j", "q", platform="foundit")
        self.assertEqual((naukri_job.job_id, naukri_job.platform, naukri_job.external_job_id), ("12345", "naukri", "12345"))
        self.assertEqual((foundit_job.job_id, foundit_job.platform, foundit_job.external_job_id), ("foundit:12345", "foundit", "12345"))

    def test_dedupe_key_normalizes_company_suffixes_and_title_tags(self) -> None:
        self.assertEqual(
            make_dedupe_key("Razorpay Technologies Pvt. Ltd.", "Senior Frontend Engineer (Remote) - Hyderabad"),
            make_dedupe_key("Razorpay Technologies India", "Senior Frontend Engineer (3-5 yrs)"),
        )
        self.assertEqual(make_dedupe_key("Unknown", "Developer"), "")

    def test_host_matches_and_registry(self) -> None:
        self.assertTrue(host_matches("https://smartapply.indeed.com/beta", ("indeed.com", "smartapply.indeed.com")))
        self.assertFalse(host_matches("https://evil-indeed.com/beta", ("indeed.com",)))
        self.assertTrue(is_implemented_portal("naukri"))
        self.assertEqual(portal_display_name("naukri"), "Naukri")
        self.assertEqual(portal_display_name("foundit"), "Foundit")
        self.assertEqual(portal_display_name("manual"), "Manual")
        catalog_ids = [item["id"] for item in list_portal_catalog()]
        self.assertEqual(catalog_ids[:5], ["naukri", "foundit", "instahyre", "cutshort", "indeed"])
        self.assertTrue(all(is_implemented_portal(pid) for pid in catalog_ids[:5]))
        with self.assertRaises(KeyError):
            get_portal("unknown_portal")

    def test_naukri_portal_adapter_metadata(self) -> None:
        portal = NaukriPortal()
        self.assertTrue(portal.is_portal_url("https://www.naukri.com/mnjuser/profile"))
        self.assertTrue(portal.is_login_url("https://www.naukri.com/nlogin/login"))
        self.assertEqual(SearchConfig.from_config().experience_years, config.EXPERIENCE_YEARS)


class TestMultiPortalTrackerAndSettings(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "applied_jobs.json"

    def test_legacy_session_and_naukri_ids_upgrade_seamlessly(self) -> None:
        legacy = {
            "runs": {},
            "jobs": {
                "1001": {
                    "job_id": "1001",
                    "title": "React Developer",
                    "company": "Razorpay Pvt Ltd",
                    "url": "https://www.naukri.com/j-1001",
                    "query": "React",
                    "status": "applied",
                    "reason": "",
                    "timestamp": datetime.now().isoformat(timespec="seconds"),
                }
            },
            "session": {"logged_in": True, "checked_at": "2026-12-15T09:00:00"},
            "refresh": {"ok": True, "at": "2026-12-15T09:00:00", "last_success": "2026-12-15T09:00:00"},
        }
        self.path.write_text(json.dumps(legacy), encoding="utf-8")
        tracker = JobTracker(self.path)
        self.assertTrue(tracker.already_processed("1001", platform="naukri"))
        self.assertTrue(tracker.already_processed("naukri:1001", platform="naukri"))
        self.assertTrue(tracker.get_session("naukri")["logged_in"])
        self.assertTrue(tracker.get_refresh("naukri")["ok"])

        # Same job on Foundit should be flagged as a cross-portal duplicate.
        dupe = tracker.find_cross_portal_duplicate("Razorpay", "React Developer (Remote)", "foundit", window_days=30)
        self.assertIsNotNone(dupe)
        self.assertEqual(dupe["job_id"], "1001")
        # Same portal is never treated as a cross-portal duplicate.
        self.assertIsNone(tracker.find_cross_portal_duplicate("Razorpay", "React Developer", "naukri", window_days=30))

        # Expired duplicate outside window is allowed again.
        tracker.data["jobs"]["1001"]["timestamp"] = (datetime.now() - timedelta(days=45)).isoformat(timespec="seconds")
        tracker.save()
        self.assertIsNone(JobTracker(self.path).find_cross_portal_duplicate("Razorpay", "React Developer", "foundit", window_days=30))

    def test_per_portal_quotas_and_insights_breakdown(self) -> None:
        tracker = JobTracker(self.path)
        tracker.record_job(job_id="1", title="Dev 1", company="A", url="https://naukri.com/1", query="q", status="applied", platform="naukri")
        tracker.record_job(job_id="foundit:1", title="Dev 2", company="B", url="https://foundit.in/1", query="q", status="applied", platform="foundit")
        self.assertEqual(tracker.get_today_cap_usage("naukri"), 1)
        self.assertEqual(tracker.get_today_cap_usage("foundit"), 1)
        self.assertEqual(tracker.get_today_cap_usage(), 2)
        records = tracker.get_jobs_by_day("all", status=None)
        self.assertEqual({job_view(r)["platformLabel"] for r in records}, {"Naukri", "Foundit"})
        insights = build_insights(records)
        self.assertEqual({item["label"]: item["count"] for item in insights["portals"]}, {"Naukri": 1, "Foundit": 1})

    def test_settings_form_validates_portals_and_dedupe_window(self) -> None:
        base = config.get_default_user_config()
        view = settings_view(base)
        self.assertIn("portal_catalog", view)
        with self.assertRaises(SettingsError) as ctx:
            merge_settings(base, {"enabled_portals": ["unknown_portal"]})
        self.assertIn("enabled_portals", ctx.exception.fields)
        with self.assertRaises(SettingsError):
            merge_settings(base, {"enabled_portals": []})
        updated = merge_settings(
            base,
            {
                "enabled_portals": ["naukri", "foundit", "instahyre", "cutshort", "indeed"],
                "cross_portal_dedupe_days": "14",
                "portal_settings": {"foundit": {"daily_cap": "20"}, "indeed": {"daily_cap": "12"}},
            },
        )
        self.assertEqual(updated["enabled_portals"], ["naukri", "foundit", "instahyre", "cutshort", "indeed"])
        self.assertEqual(updated["cross_portal_dedupe_days"], 14)
        self.assertEqual(updated["portal_settings"]["foundit"]["daily_cap"], 20)
        self.assertEqual(updated["portal_settings"]["indeed"]["daily_cap"], 12)


class TestMultiPortalRunner(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tracker = JobTracker(Path(tmp.name) / "applied_jobs.json")
        original = get_portal("foundit") if is_implemented_portal("foundit") else None
        self.addCleanup(lambda: register_portal(original) if original else unregister_portal("foundit"))

    def test_multi_portal_run_dedupes_cross_portal_and_respects_per_portal_caps(self) -> None:
        naukri_jobs = [
            JobListing("10", "Senior React Dev", "Razorpay Pvt Ltd", "", "", "https://www.naukri.com/10", "React"),
            JobListing("11", "Backend Engineer", "Zerodha", "", "", "https://www.naukri.com/11", "Backend"),
        ]
        foundit_jobs = [
            JobListing("20", "Senior React Dev (Hyderabad)", "Razorpay", "", "", "https://www.foundit.in/20", "React", platform="foundit"),
            JobListing("21", "Frontend Architect", "Swiggy", "", "", "https://www.foundit.in/21", "React", platform="foundit"),
        ]
        fake_foundit = FakeSecondPortal("foundit", jobs=foundit_jobs)
        register_portal(fake_foundit)

        automation = runner.AutomationRunner(self.tracker)
        fake_ctx = MagicMock()
        fake_ctx.__enter__.return_value = (None, MagicMock())
        fake_ctx.__exit__.return_value = False
        with (
            patch.object(runner, "open_browser", return_value=fake_ctx),
            patch.object(runner, "verify_session", return_value=True),
            patch.object(runner, "refresh_profile", return_value=True),
            patch.object(runner, "collect_jobs", return_value=naukri_jobs),
            patch.object(runner, "safe_apply_to_job", return_value=ApplyOutcome("applied", "ok")),
            patch.multiple(
                config,
                ENABLED_PORTALS=["naukri", "foundit"],
                SEARCH_QUERIES=["React", "Frontend"],
                PORTAL_SETTINGS={"naukri": {"daily_cap": 1}, "foundit": {"daily_cap": 5}},
                CROSS_PORTAL_DEDUPE_DAYS=30,
                MIN_DELAY_SECONDS=0.0,
                MAX_DELAY_SECONDS=0.0,
                RESUME_MATCH_FILTER_ENABLED=False,
                GMAIL_ADDRESS="",
            ),
        ):
            automation.run_here(dry_run=False)

        self.assertIsNone(automation.error)
        # Naukri cap=1 applies to job 10; Foundit skips job 20 as cross-portal duplicate and applies to job 21.
        self.assertEqual(self.tracker.get_job("10")["status"], "applied")
        self.assertEqual(self.tracker.get_job("foundit:20")["status"], "skipped_cross_portal_duplicate")
        self.assertEqual(self.tracker.get_job("foundit:21")["status"], "applied")
        self.assertEqual(fake_foundit.applied_ids, ["foundit:21"])
        self.assertEqual(fake_foundit.refreshed, 1)

    def test_fault_isolation_continues_other_portal_when_one_is_blocked_or_logged_out(self) -> None:
        foundit_jobs = [JobListing("30", "UI Dev", "CRED", "", "", "https://www.foundit.in/30", "UI", platform="foundit")]
        fake_foundit = FakeSecondPortal("foundit", jobs=foundit_jobs)
        register_portal(fake_foundit)

        for exc in (SessionExpiredError("Naukri expired"), SiteBlockedError("Naukri blocked")):
            with self.subTest(exc=type(exc).__name__):
                with tempfile.TemporaryDirectory() as folder:
                    tracker = JobTracker(Path(folder) / "applied_jobs.json")
                    automation = runner.AutomationRunner(tracker)
                    fake_ctx = MagicMock()
                    fake_ctx.__enter__.return_value = (None, MagicMock())
                    fake_ctx.__exit__.return_value = False
                    with (
                        patch.object(runner, "open_browser", return_value=fake_ctx),
                        patch.object(runner, "verify_session", side_effect=exc),
                        patch.multiple(
                            config,
                            ENABLED_PORTALS=["naukri", "foundit"],
                            SEARCH_QUERIES=["UI"],
                            MIN_DELAY_SECONDS=0.0,
                            MAX_DELAY_SECONDS=0.0,
                            RESUME_MATCH_FILTER_ENABLED=False,
                            GMAIL_ADDRESS="",
                        ),
                    ):
                        automation.run_here(dry_run=False)

                    self.assertIsNone(automation.error)
                    if isinstance(exc, SessionExpiredError):
                        self.assertFalse(tracker.get_session("naukri")["logged_in"])
                    self.assertTrue(tracker.get_session("foundit")["logged_in"])
                    self.assertEqual(tracker.get_job("foundit:30")["status"], "applied")

    def test_plain_browser_login_mode_uses_launch_login_browser(self) -> None:
        fake_foundit = FakeSecondPortal("foundit", login_mode="plain_browser", logged_in=True)
        register_portal(fake_foundit)
        proc = MagicMock()
        proc.poll.side_effect = [None, 0]
        fake_ctx = MagicMock()
        fake_ctx.__enter__.return_value = (None, MagicMock())
        fake_ctx.__exit__.return_value = False
        automation = runner.AutomationRunner(self.tracker)
        with (
            patch.object(runner, "launch_login_browser", return_value=proc) as launched,
            patch.object(runner, "open_browser", return_value=fake_ctx),
        ):
            automation.open_login("foundit")
            assert automation._thread is not None
            automation._thread.join(10)
        launched.assert_called_once_with("https://www.foundit.example/login")
        self.assertTrue(self.tracker.get_session("foundit")["logged_in"])


class TestHardeningFixes(BrowserTestCase):
    def test_missing_personal_fact_checks_compound_ctc_and_profile_links(self) -> None:
        with patch.object(config, "CANDIDATE_PROFILE", {"expected_ctc": "20 LPA"}):
            self.assertEqual(missing_personal_fact("What is your current and expected CTC?"), "Current CTC")
        with patch.object(config, "CANDIDATE_PROFILE", {"current_ctc": "12 LPA", "expected_ctc": "20 LPA"}):
            self.assertIsNone(missing_personal_fact("What is your current and expected CTC?"))
        with patch.object(config, "CANDIDATE_PROFILE", {}):
            self.assertEqual(missing_personal_fact("Share your GitHub profile link"), "GitHub / Portfolio URL")
            self.assertEqual(missing_personal_fact("Enter your LinkedIn URL"), "LinkedIn URL")
            self.assertIsNone(missing_personal_fact("Do you have experience with GitHub Actions?"))

    def test_applied_badge_on_similar_job_does_not_hide_apply_button(self) -> None:
        html = "<aside><span>Applied</span></aside><button onclick=\"this.innerText='Applied'\">Apply</button>"
        self.assertEqual(self.apply(html).status, "applied")

    def test_label_for_with_special_characters_does_not_crash(self) -> None:
        self.page.set_content(
            '<div id="d"><p class="msg">Willing to work onsite?</p>'
            '<input type="radio" id=":r1:\'yes" name="q"><label for=":r1:\'yes">Yes</label></div>'
        )
        drawer = self.page.locator("#d")
        question, target = _extract_current_drawer_question(drawer)
        assert question and target
        self.assertEqual(question.options, ["Yes"])
        self.assertTrue(_fill_drawer_answer(drawer, question, target, "Yes"))

    def test_stuck_repeated_question_aborts_after_first_repeat(self) -> None:
        body = (
            '<button id="apply-button" onclick="document.getElementById(\'d\').style.display=\'block\'">Apply</button>'
            '<div class="chatbot_Drawer" id="d" style="display:none"><p class="msg">Do you know Python?</p>'
            '<input type="radio" id="y" name="a"><label for="y">Yes</label>'
            '<button onclick="window.saves=(window.saves||0)+1">Save</button></div>'
        )
        result = self.apply(body)
        self.assertEqual(result.status, "unconfirmed")
        self.assertEqual(self.page.evaluate("window.saves"), 1)

    def test_disabled_next_link_and_posted_date_fallback(self) -> None:
        self.serve(
            '<div class="srp-jobtuple-wrapper" data-job-id="999">'
            '<a class="title" href="/job-listings-dev-999">Dev</a>'
            '<div>Posted 3 hours ago</div></div>'
            '<a class="disabled">Next</a>'
        )
        with patch.multiple(config, FRESHNESS_UNIT="hours", FRESHNESS_VALUE=24, FRESHNESS_DAYS=1):
            jobs = job_scraper.collect_jobs(self.page, ["dev"], [""], max_pages_per_query=3)
        self.assertEqual([j.job_id for j in jobs], ["999"])
        self.assertFalse(job_scraper._go_to_next_page(self.page))


if __name__ == "__main__":
    unittest.main()
