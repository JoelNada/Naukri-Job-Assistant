"""Drives the real interface, bridge and run loop. Only Naukri, email and file dialogs are replaced."""

from __future__ import annotations

import json
import logging
import threading
import time
import unittest
from datetime import date, datetime, timedelta
from pathlib import Path
from unittest.mock import Mock, patch

import requests
from playwright.sync_api import expect, sync_playwright

import config
import gui_app
from core import admins, runner
from core.applier import ApplyOutcome
from core.browser import find_local_browser_executable
from core.insights import build_insights
from core.job_scraper import JobListing
from core.tracker import JobTracker
from core.updates import APP_VERSION, RELEASES_URL

PAGE = Path(gui_app.__file__).parent / "ui" / "dist" / "index.html"


class AppTestCase(unittest.TestCase):
    def setUp(self) -> None:
        config.ensure_runtime_dirs()
        for path in (config.APPLIED_JOBS_FILE, config.USER_CONFIG_FILE):
            path.unlink(missing_ok=True)
            self.addCleanup(path.unlink, missing_ok=True)
        settings = {"last_seen_version": APP_VERSION, "sign_in_skipped": True, "dry_run": True, "daily_cap": 2, "search_queries": ["Dev"], "resume_match_filter_enabled": False}
        config.save_user_config({**config.get_default_user_config(), **settings})
        original = config.apply_user_config

        def apply_without_delays(cfg) -> None:
            original(cfg)
            config.MIN_DELAY_SECONDS = config.MAX_DELAY_SECONDS = 0.0

        self.enterContext(patch.object(config, "apply_user_config", apply_without_delays))
        self.mocks = {
            name: self.enterContext(patch.object(runner, name))
            for name in ("open_browser", "verify_session", "refresh_profile", "collect_jobs", "safe_apply_to_job")
        }
        browser = self.mocks["open_browser"].return_value
        browser.__enter__.return_value = (None, None)
        browser.__exit__.return_value = False
        self.mocks["verify_session"].return_value = True
        self.mocks["collect_jobs"].return_value = [
            JobListing(str(i), f"Dev {i}", "Acme", "", "", "https://www.naukri.com/x", "q") for i in range(9)
        ]
        self.mocks["safe_apply_to_job"].side_effect = lambda *_a, dry_run, **_k: ApplyOutcome("dry_run" if dry_run else "applied")
        self.api = gui_app.Api(gui_app.MemoryLogHandler())
        self.api._window = Mock()

    def call(self, name: str, *args):
        reply = getattr(self.api, name)(*args)
        self.assertTrue(reply["ok"], reply)
        return reply["data"]

    def wait_idle(self) -> None:
        thread = self.api._runner._thread
        if thread:
            thread.join(15)
            self.assertFalse(thread.is_alive(), "timed out")

    def run_once(self, dry_run: bool) -> None:
        self.call("start_run", dry_run)
        self.wait_idle()


class TestRuns(AppTestCase):
    def test_daily_cap_holds_across_runs(self) -> None:
        self.run_once(False)
        self.assertIn("limit of 2", self.api.start_run(False)["error"])
        self.assertEqual(self.mocks["safe_apply_to_job"].call_count, 2)
        self.assertEqual(self.call("get_status")["quota"], {"used": 2, "cap": 2})

    def test_only_an_explicit_false_starts_a_live_run(self) -> None:
        for value in (True, None, 0, ""):
            self.run_once(value)
        self.assertTrue(all(c.kwargs["dry_run"] is True for c in self.mocks["safe_apply_to_job"].call_args_list))
        self.assertTrue(all(c.kwargs["dry_run"] is True for c in self.mocks["refresh_profile"].call_args_list))

    def test_history_records_each_run(self) -> None:
        self.run_once(True)
        self.mocks["collect_jobs"].side_effect = RuntimeError("boom")
        self.run_once(True)
        failed, completed = JobTracker().get_runs()
        self.assertEqual((failed["status"], completed["status"]), ("failed", "completed"))
        self.assertEqual((completed["scanned"], completed["counts"]), (9, {"dry_run": 2}))
        status = self.call("get_status")
        self.assertEqual(status["state"], "idle")
        self.assertIn("went wrong", status["message"])

    def test_logged_out_user_is_told(self) -> None:
        self.mocks["verify_session"].return_value = False
        self.run_once(True)
        self.mocks["collect_jobs"].assert_not_called()
        status = self.call("get_status")
        self.assertEqual(status["message"], runner.NOT_LOGGED_IN)
        self.assertFalse(status["setup"]["session"]["logged_in"])

    def test_stop_interrupts_the_wait_between_jobs(self) -> None:
        def apply(*_a, **_k) -> ApplyOutcome:
            config.MIN_DELAY_SECONDS = config.MAX_DELAY_SECONDS = 60.0
            self.call("stop_run")
            return ApplyOutcome("dry_run")

        self.mocks["safe_apply_to_job"].side_effect = apply
        self.run_once(True)
        self.assertEqual(self.mocks["safe_apply_to_job"].call_count, 1)
        self.assertEqual(JobTracker().get_runs()[0]["status"], "stopped")

    def test_repeated_blocks_end_the_run(self) -> None:
        self.call("save_settings", {"daily_cap": 50})
        self.mocks["safe_apply_to_job"].side_effect = lambda *_a, **_k: ApplyOutcome("blocked")
        self.run_once(False)
        self.assertEqual(self.mocks["safe_apply_to_job"].call_count, runner.BLOCKED_STREAK_LIMIT)
        self.assertEqual(self.call("get_status")["message"], runner.BLOCKED_RUN_MESSAGE)

    def test_login_is_checked_once_the_window_closes(self) -> None:
        page = Mock()
        page.is_closed.return_value = False
        page.url = runner.config.NAUKRI_LOGIN_URL
        self.mocks["open_browser"].return_value.__enter__.return_value = (None, page)
        self.call("open_login")
        self.assertEqual(self.call("get_status")["state"], "login")
        self.assertFalse(self.api.start_run(True)["ok"], "only one task at a time")
        self.assertFalse(self.api.open_login()["ok"])
        self.mocks["open_browser"].assert_called_once_with(headless=False)
        page.is_closed.return_value = True
        self.wait_idle()
        self.assertTrue(self.call("get_status")["setup"]["session"]["logged_in"])

    def test_waiting_for_login_can_be_stopped(self) -> None:
        page = Mock()
        page.is_closed.return_value = False
        page.url = runner.config.NAUKRI_LOGIN_URL
        self.mocks["open_browser"].return_value.__enter__.return_value = (None, page)
        self.call("open_login")
        self.call("stop_run")
        self.wait_idle()
        self.mocks["verify_session"].assert_not_called()


class TestJobs(AppTestCase):
    def record(self, job_id: str, status: str) -> None:
        self.api._tracker.record_job(job_id=job_id, title="Dev", company="Acme", url="https://x.example", query="q", status=status)

    def test_old_history_files_still_open(self) -> None:
        old = {"job_id": "1", "title": "Dev", "company": "A", "url": "u", "query": "q", "status": "applied", "reason": "", "timestamp": "2026-01-02T10:00:00"}
        config.APPLIED_JOBS_FILE.write_text(json.dumps({"runs": {}, "jobs": {"1": old}}), encoding="utf-8")
        data = self.call("get_data")
        self.assertEqual(data["jobs"][0]["stage"], "applied")
        self.assertEqual(data["runs"], [])

    def test_saving_waits_while_another_program_reads_the_file(self) -> None:
        self.record("1", "applied")
        with config.APPLIED_JOBS_FILE.open() as held:
            release = threading.Timer(0.3, held.close)
            release.start()
            self.record("2", "applied")
            release.join()
        self.assertEqual(len(JobTracker().data["jobs"]), 2)

    def test_a_failed_read_never_empties_the_history(self) -> None:
        self.record("1", "applied")
        self.api._tracker._signature = None  # as if another program had changed the file
        with patch.object(Path, "read_bytes", side_effect=OSError("disk error")):
            self.assertFalse(self.api.get_status()["ok"])
        self.record("2", "applied")
        self.assertEqual(len(JobTracker().data["jobs"]), 2)

    def test_stage_survives_restart_and_later_results(self) -> None:
        self.record("1", "skipped_external")
        self.call("set_stage", "1", "interview", "2030-05-01T10:30")
        self.record("1", "failed")
        job = JobTracker().get_job("1")
        self.assertEqual((job["stage"], job["interview_at"]), ("interview", "2030-05-01T10:30"))

    def test_a_job_the_user_applied_to_is_never_applied_to_again(self) -> None:
        self.record("0", "skipped_external")
        self.record("1", "dry_run")
        self.call("set_stage", "0", "applied")
        self.call("set_stage", "1", "saved")
        self.run_once(False)
        applied = [c.args[1].job_id for c in self.mocks["safe_apply_to_job"].call_args_list]
        self.assertEqual(applied, ["1", "2"])
        self.assertEqual(self.call("get_data")["insights"]["pipeline"]["saved"], 0, "a saved job moves on once applied to")

    def test_only_manual_applications_can_be_removed(self) -> None:
        self.record("1", "applied")
        self.assertFalse(self.api.remove_application("1")["ok"])
        job_id = self.call("add_application", {"title": "Dev", "company": "Acme"})
        self.call("remove_application", job_id)
        self.assertEqual(len(self.call("get_data")["jobs"]), 1)

    def test_bad_manual_applications_are_refused(self) -> None:
        tomorrow = (date.today() + timedelta(days=1)).isoformat()
        for bad in ({"title": " "}, {"url": "javascript:alert(1)"}, {"day": tomorrow}, {"stage": "nope"}):
            with self.subTest(bad=bad):
                self.assertFalse(self.api.add_application({"title": "Dev", "company": "Acme", **bad})["ok"])

    def test_open_job_only_opens_web_links(self) -> None:
        self.record("1", "applied")
        self.api._tracker.data["jobs"]["2"] = {**self.api._tracker.data["jobs"]["1"], "job_id": "2", "url": "file:///C:/Windows/notepad.exe"}
        with patch.object(gui_app.webbrowser, "open") as opened:
            self.assertFalse(self.api.open_job("2")["ok"])
            self.assertFalse(self.api.open_job("https://evil.example")["ok"])
            opened.assert_not_called()
            self.call("open_job", "1")
            opened.assert_called_once_with("https://x.example")

    def test_export_to_a_locked_file_is_reported(self) -> None:
        self.record("1", "applied")
        self.api._window.create_file_dialog.return_value = str(config.DATA_DIR)
        self.assertIn("Excel", self.api.export_csv(["1"])["error"])

    def test_figures_compare_the_last_30_days_with_the_30_before(self) -> None:
        today = date(2026, 6, 30)

        def job(days_ago: int, **extra) -> dict:
            when = datetime.combine(today - timedelta(days=days_ago), datetime.min.time()).isoformat()
            return {"status": "applied", "timestamp": when, "query": "q", "reason": "", **extra}

        insights = build_insights([job(0), job(29), job(30), job(59), job(60), job(1, status="failed")], today)
        self.assertEqual(insights["kpis"]["applications"], {"value": 2, "previous": 2})
        self.assertEqual(sum(d["count"] for d in insights["activity"]["90"]), 5)
        self.assertEqual([len(insights["activity"][k]) for k in ("7", "30", "90")], [7, 30, 90])


class TestSettings(AppTestCase):
    def test_invalid_numbers_are_refused_not_replaced(self) -> None:
        for key, bad in [("daily_cap", "abc"), ("daily_cap", "²"), ("notify_email_to", "not an address"), ("experience_years", "-3"), ("freshness_value", "")]:
            with self.subTest(key=key, bad=bad):
                reply = self.api.save_settings({key: bad, "gemini_model": "changed"})
                self.assertEqual(list(reply["fields"]), [key])
        self.assertNotEqual(self.call("get_settings")["gemini_model"], "changed", "nothing is saved when one value is wrong")

    def test_secrets_are_never_sent_to_the_page(self) -> None:
        self.call("save_settings", {"gemini_api_key": "FAKE-KEY"})
        self.call("save_settings", {"daily_cap": 9})
        everything = json.dumps([getattr(self.api, name)() for name in ("get_settings", "get_status", "get_data", "get_log")])
        self.assertNotIn("FAKE", everything)
        self.assertEqual(self.call("get_settings")["secrets_saved"], {"gemini_api_key": True})
        self.assertEqual(config.GEMINI_API_KEY, "FAKE-KEY", "saving other settings keeps the key")

    def test_connecting_gmail_sends_one_welcome_and_test_emails_need_it(self) -> None:
        self.assertIn("Connect Gmail first", self.api.send_test_email()["error"])
        with (
            patch.object(gui_app.gmail, "connect", return_value=("me@gmail.com", "Asha")),
            patch.object(gui_app, "send_welcome") as welcome,
        ):
            view = self.call("connect_gmail")
            self.call("connect_gmail")
        self.assertEqual(view["gmail"]["address"], "me@gmail.com")
        welcome.assert_called_once_with("me@gmail.com", "Asha")
        with patch.object(gui_app.gmail, "disconnect") as disconnect:
            self.assertEqual(self.call("disconnect_gmail")["gmail"]["address"], "")
        disconnect.assert_called_once()

    def test_autofill_keeps_details_the_resume_does_not_mention(self) -> None:
        self.call("save_settings", {"resume_path": __file__, "gemini_api_key": "FAKE", "candidate_profile": {"full_name": "Asha", "expected_ctc": "12 LPA"}})
        with patch.object(gui_app, "extract_profile_and_keywords_from_resume") as extract:
            extract.side_effect = RuntimeError("Gemini is busy")
            self.assertEqual(self.api.autofill_from_resume()["error"], "Gemini is busy")
            extract.side_effect = None
            extract.return_value = {"full_name": "", "skills": "Python", "search_queries": ["Python Developer"]}
            settings = self.call("autofill_from_resume")
        profile = settings["candidate_profile"]
        self.assertEqual((profile["full_name"], profile["expected_ctc"], profile["skills"]), ("Asha", "12 LPA", "Python"))
        self.assertEqual(settings["search_queries"], ["Python Developer"])

    def test_log_reaches_the_page_and_a_file(self) -> None:
        root = logging.getLogger()
        self.addCleanup(setattr, root, "handlers", list(root.handlers))
        self.addCleanup(root.setLevel, root.level)
        memory = gui_app.setup_logging()
        root.warning("log-check")
        self.assertIn("log-check", memory.lines[-1])
        self.assertIn("log-check", "".join(p.read_text(encoding="utf-8") for p in config.LOGS_DIR.glob("*.log")))


@unittest.skipUnless(PAGE.exists(), "build the interface first: npm run build in ui/")
def release(tag: str, **fields) -> Mock:
    reply = Mock(status_code=200)
    reply.json.return_value = {"tag_name": tag, "body": "## Changes\n- **Faster** search", "assets": [], **fields}
    return reply


class TestVersions(AppTestCase):
    def restart(self) -> str | None:
        self.api = gui_app.Api(gui_app.MemoryLogHandler())
        return self.call("get_app_info")["upgradedFrom"]

    def check(self, reply: Mock) -> dict | None:
        with patch("core.updates.requests.get", return_value=reply):
            self.call("check_for_updates")
        return self.call("get_status")["update"]

    def test_only_newer_releases_are_offered(self) -> None:
        self.assertEqual(self.check(release("v99.0.0"))["version"], "99.0.0")
        for tag in (f"v{APP_VERSION}", "v1.0.0", "v99.0.0-beta", "nightly"):
            self.assertIsNone(self.check(release(tag)), tag)
        self.assertIsNone(self.check(Mock(status_code=404)))

    def test_download_never_leaves_the_project_releases(self) -> None:
        name = "NaukriJobAssistant_Setup.exe"
        good = f"{RELEASES_URL}download/v99.0.0/{name}"
        for url, opened in ((good, good), (f"https://example.com/{name}", f"{RELEASES_URL}latest")):
            self.check(release("v99.0.0", assets=[{"name": name, "browser_download_url": url}]))
            with patch("gui_app.webbrowser.open") as browser:
                self.call("open_update")
            browser.assert_called_once_with(opened)

    def test_failed_check_is_explained(self) -> None:
        with patch("core.updates.requests.get", side_effect=requests.ConnectionError("offline")):
            reply = self.api.check_for_updates()
        self.assertFalse(reply["ok"])
        self.assertIn("internet connection", reply["error"])

    def test_upgrade_is_explained_until_seen(self) -> None:
        config.save_user_config({k: v for k, v in config.load_user_config().items() if k != "last_seen_version"})
        self.assertEqual(self.restart(), "1.0.0")
        self.assertEqual(self.restart(), "1.0.0")
        self.call("mark_version_seen")
        self.assertIsNone(self.restart())

    def test_saving_settings_keeps_the_seen_version(self) -> None:
        self.call("save_settings", {"daily_cap": 5})
        self.assertIsNone(self.restart())

    def test_unreadable_settings_are_not_overwritten_at_start(self) -> None:
        config.USER_CONFIG_FILE.write_text("{broken", encoding="utf-8")
        self.assertIsNone(self.restart())
        if config.USER_CONFIG_FILE.exists():
            self.assertEqual(config.USER_CONFIG_FILE.read_text(encoding="utf-8"), "{broken")

    def test_new_user_is_not_treated_as_upgraded_later(self) -> None:
        config.USER_CONFIG_FILE.unlink()
        self.assertIsNone(self.restart())
        self.assertIsNone(self.restart())


class TestInterface(AppTestCase):
    """Clicks through the built page in a real browser, connected to the real bridge."""

    def setUp(self) -> None:
        super().setUp()
        playwright = self.enterContext(sync_playwright())
        browser = playwright.chromium.launch(executable_path=find_local_browser_executable(), headless=True)
        self.addCleanup(browser.close)
        self.page = browser.new_page(viewport={"width": 1440, "height": 940})
        self.errors: list[str] = []
        self.page.on("pageerror", lambda error: self.errors.append(str(error)))
        self.page.on("console", lambda message: self.errors.append(message.text) if message.type == "error" else None)
        self.page.expose_function("callPython", lambda name, args: getattr(self.api, name)(*args))
        self.page.add_init_script("window.pywebview = {api: new Proxy({}, {get: (_, name) => (...args) => window.callPython(name, args)})}")

    def open(self) -> None:
        self.page.goto(PAGE.as_uri())
        expect(self.page.get_by_role("heading", level=1)).to_be_visible()

    def tearDown(self) -> None:
        self.assertEqual(self.errors, [])

    def click(self, name: str) -> None:
        self.page.get_by_role("button", name=name, exact=True).click()

    def wait_for_run(self) -> None:
        # The page calls Python through this thread, so keep it serviced while waiting.
        deadline = time.monotonic() + 15
        while not JobTracker().get_runs() and time.monotonic() < deadline:
            self.page.wait_for_timeout(50)
        self.wait_idle()

    def test_every_page_opens(self) -> None:
        self.open()
        for name in ("Action required", "Applications", "Automation", "Interviews", "Analytics", "Settings", "Dashboard"):
            self.page.get_by_label("Sidebar").get_by_role("button", name=name).click()
            expect(self.page.get_by_role("heading", level=1)).to_be_visible()
        expect(self.page.get_by_role("heading", name="Search & limits")).to_be_visible()

    def test_admin_dashboard_opens_only_for_app_builders(self) -> None:
        self.open()
        expect(self.page.get_by_role("button", name="Admin")).to_have_count(0)
        with (
            patch.dict(admins.ADMINS, {"Builder": admins.fingerprint("me@gmail.com")}),
            patch.object(gui_app.gmail, "connect", return_value=("me@gmail.com", "Asha")),
            patch.object(gui_app, "send_welcome"),
        ):
            self.call("connect_gmail")
            self.open()
            self.click("Admin")
        expect(self.page.get_by_role("heading", name="Admin dashboard")).to_be_visible()
        expect(self.page.get_by_text("These are sample numbers")).to_be_visible()
        self.click("Back to app")
        expect(self.page.get_by_role("button", name="Admin")).to_be_visible()

    def test_first_start_asks_to_sign_in_and_can_be_skipped(self) -> None:
        self.call("save_settings", {"sign_in_skipped": False})
        self.page.goto(PAGE.as_uri())
        expect(self.page.get_by_role("button", name="Continue with Google")).to_be_visible()
        with patch.object(gui_app.gmail, "connect", side_effect=gui_app.gmail.GmailError("Google did not give permission, so Gmail was not connected.")):
            self.click("Continue with Google")
            expect(self.page.get_by_text("Google did not give permission")).to_be_visible()
        self.click("Continue without signing in")
        expect(self.page.get_by_role("heading", level=1)).to_be_visible()
        self.page.reload()
        expect(self.page.get_by_role("heading", level=1)).to_be_visible()
        expect(self.page.get_by_role("button", name="Continue with Google")).to_have_count(0)

    def test_tour_visits_every_change_and_is_shown_once(self) -> None:
        self.api._upgraded_from = "1.0.0"
        self.open()
        expect(self.page.get_by_role("button", name="Show me")).to_be_focused()
        self.click("Show me")
        tour = self.page.get_by_role("dialog")
        for step in range(1, 7):
            expect(tour.get_by_text(f"{step} of 6")).to_be_visible()
            self.page.wait_for_timeout(700)
            # The highlight must sit on a real section, and the top bar must stay in place.
            light, card = (self.page.locator(name).bounding_box() for name in (".tour-light", ".tour-card"))
            self.assertGreater(light["width"], 100, step)
            self.assertEqual(self.page.locator("header").first.bounding_box()["y"], 0, step)
            self.assertGreaterEqual(card["x"], 0)
            self.assertLessEqual(card["y"] + card["height"], 940)
            self.click("Next" if step < 6 else "Done")
        expect(tour).to_have_count(0)
        expect(self.page.get_by_role("heading", name="Automation control")).to_be_visible()
        self.page.wait_for_timeout(300)
        self.assertEqual(config.load_user_config()["last_seen_version"], APP_VERSION)
        self.open()
        expect(tour).to_have_count(0)

    def test_update_notice_can_wait_or_open_the_download(self) -> None:
        self.api._updates.available = {"version": "99.0.0", "notes": ["Faster search"], "url": RELEASES_URL + "latest"}
        self.open()
        notice = self.page.get_by_role("status", name="Update available")
        expect(notice).to_contain_text("Faster search")
        self.click("Later")
        expect(notice).to_have_count(0)
        self.open()
        with patch("gui_app.webbrowser.open") as browser:
            self.click("Download update")
            expect(notice).to_have_count(0)
        browser.assert_called_once_with(RELEASES_URL + "latest")

    def test_logo_opens_the_dashboard(self) -> None:
        self.open()
        self.page.get_by_label("Sidebar").get_by_role("button", name="Settings").click()
        expect(self.page.get_by_role("heading", level=1)).to_have_text("Settings")
        self.page.get_by_role("button", name="go to dashboard").click()
        expect(self.page.get_by_role("heading", name="Automation control")).to_be_visible()

    def test_sidebar_expands_and_is_remembered(self) -> None:
        self.open()
        self.click("Keep open")
        expect(self.page.get_by_role("button", name="Unpin sidebar")).to_be_visible()
        self.page.wait_for_timeout(200)
        self.open()
        expect(self.page.get_by_role("button", name="Unpin sidebar")).to_be_visible()

    def test_live_run_needs_confirmation(self) -> None:
        self.call("save_settings", {"dry_run": False})
        self.open()
        self.click("Start automation")
        self.click("Cancel")
        self.mocks["open_browser"].assert_not_called()
        self.click("Start automation")
        self.page.keyboard.press("Escape")
        self.click("Start automation")
        self.click("Start applying")
        self.wait_for_run()
        self.assertFalse(JobTracker().get_runs()[0]["dry_run"])
        expect(self.page.get_by_text("2 / 2")).to_be_visible()

    def test_dry_run_button_never_applies_even_in_live_mode(self) -> None:
        self.call("save_settings", {"dry_run": False})
        self.open()
        self.click("Dry run")
        self.wait_for_run()
        self.assertTrue(JobTracker().get_runs()[0]["dry_run"])

    def test_starting_uses_unsaved_search_edits_and_refuses_bad_ones(self) -> None:
        self.open()
        limit = self.page.get_by_label("Applications per day")
        limit.fill("abc")
        self.click("Start automation")
        expect(self.page.get_by_text("Daily limit must be a whole number").first).to_be_visible()
        self.mocks["open_browser"].assert_not_called()
        limit.fill("1")
        self.click("Start automation")
        self.wait_for_run()
        self.assertEqual(self.mocks["safe_apply_to_job"].call_count, 1)

    def test_add_application_then_schedule_interview(self) -> None:
        self.open()
        self.click("Add application")
        dialog = self.page.get_by_role("dialog")
        dialog.get_by_label("Job title").fill("<b>Tester</b>")
        dialog.get_by_label("Company").fill("Globex")
        dialog.get_by_role("button", name="Add application").click()
        self.page.get_by_role("button", name="Actions for <b>Tester</b> at Globex").click()
        self.click("Schedule interview")
        self.page.get_by_label("Date and time").fill("2035-01-02T10:30")
        self.click("Save interview")
        upcoming = self.page.get_by_role("region", name="Upcoming interviews")
        expect(upcoming.get_by_text("<b>Tester</b>")).to_be_visible()
        expect(upcoming.get_by_text("2 Jan")).to_be_visible()

    def test_saved_key_is_not_shown_and_can_be_removed(self) -> None:
        self.call("save_settings", {"gemini_api_key": "FAKE"})
        self.open()
        self.page.get_by_label("Sidebar").get_by_role("button", name="Settings").click()
        expect(self.page.get_by_label("API key")).to_have_value("")
        self.click("Remove saved key")
        expect(self.page.get_by_text("Create a key in Google AI Studio")).to_be_visible()
        self.assertEqual(config.GEMINI_API_KEY, "")

    def test_search_covers_a_long_history_quickly(self) -> None:
        tracker = JobTracker()
        for i in range(3000):
            tracker.data["jobs"][str(i)] = {
                "job_id": str(i), "title": f"Dev {i}", "company": "Acme", "url": "https://www.naukri.com/x", "query": "q",
                "status": "failed" if i % 2 else "applied", "reason": "[72% Match] ok", "timestamp": f"2026-01-0{i % 5 + 1}T10:00:00",
            }  # fmt: skip
        tracker.save()
        start = time.monotonic()
        self.open()
        self.page.keyboard.press("Control+k")
        self.page.keyboard.type("dev 2999")
        self.page.keyboard.press("Enter")
        expect(self.page.get_by_role("heading", name="1 job", exact=True)).to_be_visible()
        expect(self.page.get_by_role("cell", name="72%")).to_be_visible()
        self.assertLess(time.monotonic() - start, 8)


if __name__ == "__main__":
    unittest.main()
