"""Drives the real desktop window with dialogs and the browser replaced."""

from __future__ import annotations

import logging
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
        root = logging.getLogger()
        self.addCleanup(setattr, root, "handlers", list(root.handlers))
        self.jobs = [JobListing(str(i), "Dev", "Acme", "", "", "https://www.naukri.com/x", "q") for i in range(9)]
        self.mocks = {}
        for name in ("messagebox", "open_browser", "verify_session", "refresh_profile", "collect_jobs", "safe_apply_to_job", "human_delay"):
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
