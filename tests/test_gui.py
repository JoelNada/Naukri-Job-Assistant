"""Drives the real desktop window with dialogs and the browser replaced."""

from __future__ import annotations

import logging
import threading
import time
import unittest
from pathlib import Path
from unittest.mock import patch

import config
import gui_app
from core.applier import ApplyOutcome
from core.job_scraper import JobListing
from core.tracker import JobTracker


class TestGui(unittest.TestCase):
    def setUp(self) -> None:
        config.ensure_runtime_dirs()
        for path in (config.APPLIED_JOBS_FILE, config.USER_CONFIG_FILE):
            path.unlink(missing_ok=True)
            self.addCleanup(path.unlink, missing_ok=True)
        config.save_user_config({**config.get_default_user_config(), "dry_run": True, "daily_cap": 2})
        self.enterContext(patch.object(config, "apply_user_config", self.apply_without_delays(config.apply_user_config)))
        root = logging.getLogger()
        self.addCleanup(setattr, root, "handlers", list(root.handlers))
        self.jobs = [JobListing(str(i), "Dev", "Acme", "", "", "https://www.naukri.com/x", "q") for i in range(9)]
        self.mocks = {}
        for name in ("messagebox", "open_browser", "verify_session", "refresh_profile", "collect_jobs", "safe_apply_to_job"):
            patcher = patch.object(gui_app, name)
            self.mocks[name] = patcher.start()
            self.addCleanup(patcher.stop)
        browser = self.mocks["open_browser"].return_value
        browser.__enter__.return_value = (None, None)
        browser.__exit__.return_value = False
        self.mocks["collect_jobs"].return_value = self.jobs
        self.mocks["safe_apply_to_job"].side_effect = lambda *_a, dry_run, **_k: ApplyOutcome("dry_run" if dry_run else "applied")
        self.app = gui_app.NaukriAssistantApp()
        self.addCleanup(self.app.destroy)

    @staticmethod
    def apply_without_delays(original):
        def apply(cfg) -> None:
            original(cfg)
            config.MIN_DELAY_SECONDS = config.MAX_DELAY_SECONDS = 0.0

        return apply

    def drive(self, action, done) -> None:
        """Run the real Tk main loop: start `action`, then wait until `done` returns True."""
        deadline = time.monotonic() + 15
        result = {"done": False, "active": True}

        def poll() -> None:
            if not result["active"]:
                return
            # Keep polling after quit(): customtkinter handles events before its loop starts, which loses a quit.
            self.app.after(20, poll)
            result["done"] = done()
            if result["done"] or time.monotonic() > deadline:
                self.app.quit()

        self.app.after(0, action)
        self.app.after(20, poll)
        self.app.mainloop()
        result["active"] = False
        self.assertTrue(result["done"], "timed out")

    def run_once(self) -> None:
        self.app.worker_thread = None

        def finished() -> bool:
            thread = self.app.worker_thread
            return (thread is None or not thread.is_alive()) and self.app.start_btn.cget("state") == "normal"

        self.drive(self.app.start_btn.invoke, finished)

    def test_daily_cap_holds_across_runs(self) -> None:
        self.app.dry_run_var.set(False)
        self.mocks["messagebox"].askyesno.return_value = True
        for _ in range(3):
            self.run_once()
        self.assertEqual(self.mocks["safe_apply_to_job"].call_count, 2)
        self.assertEqual(JobTracker().get_today_cap_usage(), 2)

    def test_live_run_needs_confirmation(self) -> None:
        self.app.dry_run_var.set(False)
        self.mocks["messagebox"].askyesno.return_value = False
        self.run_once()
        self.mocks["open_browser"].assert_not_called()

    def test_dry_run_does_not_edit_profile(self) -> None:
        self.app.refresh_var.set(True)
        self.run_once()
        self.assertTrue(self.mocks["refresh_profile"].call_args.kwargs["dry_run"])
        self.assertTrue(all(c.kwargs["dry_run"] for c in self.mocks["safe_apply_to_job"].call_args_list))
        self.mocks["messagebox"].askyesno.assert_not_called()

    def test_logged_out_user_is_told(self) -> None:
        self.mocks["verify_session"].return_value = False
        self.run_once()
        self.mocks["collect_jobs"].assert_not_called()
        self.mocks["messagebox"].showwarning.assert_called_once()

    def test_start_button_recovers_from_any_error(self) -> None:
        with patch.object(gui_app, "QuestionnaireSolver", side_effect=RuntimeError("boom")):
            self.run_once()

    def test_stop_interrupts_the_wait_between_jobs(self) -> None:
        started = []

        def apply(*_a, **_k) -> ApplyOutcome:
            config.MIN_DELAY_SECONDS = config.MAX_DELAY_SECONDS = 60.0
            started.append(time.monotonic())
            self.app.after(200, self.app.stop_btn.invoke)
            return ApplyOutcome("dry_run")

        self.mocks["safe_apply_to_job"].side_effect = apply
        self.run_once()
        self.assertEqual(len(started), 1)
        self.assertLess(time.monotonic() - started[0], 5)

    def test_invalid_numbers_are_refused_not_replaced(self) -> None:
        warn = self.mocks["messagebox"].showwarning
        for var, bad in [("daily_cap_var", "abc"), ("smtp_port_var", "99999"), ("exp_years_var", "-3"), ("freshness_var", "")]:
            with self.subTest(var=var):
                warn.reset_mock()
                field = getattr(self.app, var)
                good = field.get()
                field.set(bad)
                self.run_once()
                warn.assert_called_once()
                self.mocks["open_browser"].assert_not_called()
                field.set(good)
        self.assertTrue(self.app._save_settings(silent=True))

    def test_slow_mail_server_does_not_freeze_the_window(self) -> None:
        self.app.smtp_user_var.set("a@example.com")
        self.app.smtp_pass_var.set("FAKE")
        self.app.notify_to_var.set("b@example.com")
        window_responded = threading.Event()
        results = []

        def slow_send(**_kwargs) -> None:
            # Only the window's own thread can set the event, so this fails if sending blocks it.
            self.app.after(0, window_responded.set)
            results.append(window_responded.wait(5))

        with patch.object(gui_app, "_send_email", side_effect=slow_send):
            self.drive(self.app.test_email_btn.invoke, lambda: self.mocks["messagebox"].showinfo.called)
        self.assertEqual(results, [True])

    def test_wizard_does_not_return_after_being_skipped(self) -> None:
        config.USER_CONFIG_FILE.unlink()
        wizard = gui_app.SetupWizardModal(self.app)
        self.mocks["messagebox"].askyesno.return_value = False
        wizard.next_btn.invoke()
        self.assertEqual(wizard.step, 0, "an empty key needs a decision")
        wizard._finish()
        self.assertTrue(config.USER_CONFIG_FILE.exists())

    def test_job_list_is_fast_and_filters(self) -> None:
        tracker = JobTracker()
        for i in range(2000):
            tracker.data["jobs"][str(i)] = {
                "job_id": str(i), "title": f"Dev {i}", "company": "Acme", "url": "https://www.naukri.com/x",
                "status": "failed" if i % 2 else "applied", "reason": "[72% Match] ok",
                "timestamp": f"2026-01-0{i % 5 + 1}T10:00:00",
            }  # fmt: skip
        tracker.save()
        self.app.applied_day_var.set(gui_app.ALL_DATES)
        self.app.applied_status_var.set("Failed")
        start = time.monotonic()
        self.app._refresh_applied_jobs()
        self.app.update_idletasks()
        self.assertLess(time.monotonic() - start, 3)
        rows = self.app.applied_table.get_children()
        self.assertEqual(len(rows), 1000)
        self.assertEqual(self.app.applied_table.set(rows[0], "match"), "72%")

    def test_export_to_a_locked_file_is_reported(self) -> None:
        JobTracker().record_job(job_id="1", title="Dev", company="A", url="u", query="q", status="applied")
        with patch.object(gui_app.filedialog, "asksaveasfilename", return_value=str(config.DATA_DIR)):
            self.app._export_applied_csv()
        self.mocks["messagebox"].showerror.assert_called_once()

    def test_log_file_is_written(self) -> None:
        logging.getLogger().warning("log-file-check")
        logs = "".join(p.read_text(encoding="utf-8") for p in config.LOGS_DIR.glob("*.log"))
        self.assertIn("log-file-check", logs)

    def test_autofill_errors_are_always_shown(self) -> None:
        self.app.resume_path_var.set(str(Path(__file__)))
        self.app.gemini_key_var.set("FAKE")
        show = self.mocks["messagebox"].showerror
        with patch.object(gui_app, "extract_profile_and_keywords_from_resume", side_effect=RuntimeError("boom")):
            for count in range(1, 21):
                self.drive(self.app._autofill_from_resume, lambda n=count: show.call_count == n)
        self.assertEqual(self.app.autofill_btn.cget("state"), "normal")


if __name__ == "__main__":
    unittest.main()
