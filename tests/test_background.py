"""Runs without the window: the daily schedule, what it may do, and the commands that set it up."""

from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path
from unittest.mock import patch

import config
import gui_app
from core import background, schedule
from core.browser import SessionExpiredError
from core.runner import NOT_LOGGED_IN, AutomationRunner
from core.tracker import JobTracker

ROOT = Path(gui_app.__file__).parent


class TestScheduledRun(unittest.TestCase):
    def setUp(self) -> None:
        config.ensure_runtime_dirs()
        for path in (config.APPLIED_JOBS_FILE, config.USER_CONFIG_FILE):
            path.unlink(missing_ok=True)
            self.addCleanup(path.unlink, missing_ok=True)
        self.enterContext(patch.object(background, "setup_logging"))
        self.enterContext(patch.object(background, "has_saved_profile", return_value=True))
        self.sent = self.enterContext(patch.object(background, "send_summary_notification"))

    def scheduled(self, *, error: Exception | None = None, **settings) -> tuple[int, list[bool]]:
        config.save_user_config({**config.get_default_user_config(), "search_queries": ["Dev"], **settings})
        runs: list[bool] = []

        def run_here(automation, dry_run, **_kwargs) -> None:
            runs.append(dry_run)
            automation.error = error
            automation.message = str(error or "")

        with patch.object(AutomationRunner, "run_here", run_here):
            return background.run_scheduled(), runs

    def test_nothing_runs_until_the_user_switches_it_on(self) -> None:
        self.assertEqual(self.scheduled(), (0, []))

    def test_it_is_a_dry_run_unless_live_was_chosen_for_the_schedule(self) -> None:
        # The main window may be set to live. That choice was not made for runs nobody is watching.
        self.assertEqual(self.scheduled(schedule_enabled=True, dry_run=False), (0, [True]))
        self.assertEqual(self.scheduled(schedule_enabled=True, schedule_live="yes"), (0, [True]))
        self.assertEqual(self.scheduled(schedule_enabled=True, schedule_live=True), (0, [False]))

    def test_a_live_run_happens_once_a_day(self) -> None:
        settings = {"schedule_enabled": True, "schedule_live": True}
        self.assertEqual(self.scheduled(**settings), (0, [False]))
        self.assertEqual(self.scheduled(**settings), (0, []))

    def test_a_damaged_settings_file_starts_nothing(self) -> None:
        config.USER_CONFIG_FILE.write_text("{broken", encoding="utf-8")
        with patch.object(AutomationRunner, "run_here") as run:
            self.assertEqual(background.run_scheduled(), 0)
        run.assert_not_called()
        config.load_user_config()

    def test_the_user_is_told_when_a_login_is_needed(self) -> None:
        code, _runs = self.scheduled(schedule_enabled=True, error=SessionExpiredError(NOT_LOGGED_IN))
        self.assertEqual(code, 2)
        self.assertIn(NOT_LOGGED_IN, self.sent.call_args.args[1])
        self.assertFalse(JobTracker().has_completed_run_today())


class TestSchedule(unittest.TestCase):
    def test_windows_task(self) -> None:
        with patch.object(schedule, "command", return_value=[r"C:\A & B\App.exe", r"C:\My Files\gui_app.py", "--scheduled"]):
            task = ET.fromstring(schedule.task_xml("09:30", "PC\\Me").encode("utf-16"))
        found = {element.tag.split("}")[1]: element.text for element in task.iter()}
        self.assertEqual(found["Command"], r"C:\A & B\App.exe")
        self.assertEqual(found["Arguments"], r'"C:\My Files\gui_app.py" --scheduled')
        self.assertTrue(found["StartBoundary"].endswith("T09:30:00"))
        self.assertEqual((found["StartWhenAvailable"], found["MultipleInstancesPolicy"], found["LogonType"]), ("true", "IgnoreNew", "InteractiveToken"))

    def test_linux_timer(self) -> None:
        with patch.object(schedule, "command", return_value=["/opt/my app/100%/app", "--scheduled"]):
            files = schedule.unit_files("09:30")
        self.assertIn('ExecStart="/opt/my app/100%%/app" "--scheduled"\n', files["naukri-job-assistant.service"])
        self.assertIn("OnCalendar=*-*-* 09:30:00\nPersistent=true\n", files["naukri-job-assistant.timer"])

    def test_each_system_gets_its_own_commands(self) -> None:
        for platform, at, expected in (
            ("win32", "09:30", ["schtasks /create"]),
            ("win32", None, ["schtasks /query", "schtasks /delete"]),
            ("linux", "09:30", ["systemctl --user daemon-reload", "systemctl --user enable", "systemctl --user restart"]),
            ("linux", None, ["systemctl --user disable"]),
        ):
            with (
                self.subTest(platform=platform, at=at),
                tempfile.TemporaryDirectory() as folder,
                patch.dict(os.environ, {"XDG_CONFIG_HOME": folder}),
                patch.object(schedule.sys, "platform", platform),
                patch.object(schedule, "_run", return_value=True) as run,
            ):
                os.environ.pop("NAUKRI_DATA_DIR")
                units = Path(folder) / "systemd" / "user"
                if platform == "linux" and at is None:
                    units.mkdir(parents=True)
                    for name in schedule.unit_files("10:00"):
                        (units / name).touch()
                schedule.set_daily_run(at)
                for call, start in zip(run.call_args_list, expected, strict=True):
                    self.assertTrue(" ".join(call.args).startswith(start), call)
                if platform == "linux":
                    self.assertEqual(len(list(units.iterdir())), 2 if at else 0)

    def test_a_refusal_is_reported(self) -> None:
        with patch.dict(os.environ), patch.object(schedule.sys, "platform", "win32"), patch.object(schedule, "_run", return_value=False):
            os.environ.pop("NAUKRI_DATA_DIR")
            with self.assertRaisesRegex(RuntimeError, "did not accept"):
                schedule.set_daily_run("09:30")

    def test_a_test_copy_never_touches_the_real_schedule(self) -> None:
        with patch.object(schedule, "_run") as run, self.assertRaises(ValueError):
            schedule.set_daily_run("09:30")
        run.assert_not_called()

    def test_the_installer_removes_the_same_task(self) -> None:
        self.assertIn(f'/tn ""{schedule.TASK_NAME}""', (ROOT / "installer.iss").read_text(encoding="utf-8"))

    def test_settings(self) -> None:
        config.ensure_runtime_dirs()
        config.USER_CONFIG_FILE.unlink(missing_ok=True)
        self.addCleanup(config.USER_CONFIG_FILE.unlink, missing_ok=True)
        api = gui_app.Api(gui_app.MemoryLogHandler())
        with patch.object(gui_app, "set_daily_run") as change:
            self.assertTrue(api.save_settings({"daily_cap": 5})["ok"])
            self.assertTrue(api.save_settings({"schedule_time": "09:30"})["ok"])
            change.assert_not_called()
            self.assertTrue(api.save_settings({"schedule_enabled": True})["ok"])
            change.assert_called_with("09:30")
            self.assertTrue(api.save_settings({"schedule_time": "18:05"})["ok"])
            change.assert_called_with("18:05")
            self.assertFalse(api.save_settings({"schedule_time": "25:00"})["ok"])
            self.assertTrue(api.save_settings({"schedule_enabled": False})["ok"])
            change.assert_called_with(None)
            change.side_effect = RuntimeError(schedule.FAILED)
            self.assertFalse(api.save_settings({"schedule_enabled": True})["ok"])
        self.assertFalse(config.load_user_config()["schedule_enabled"], "a refused schedule must not look switched on")


class TestStartingWithoutTheWindow(unittest.TestCase):
    def test_the_scheduled_command_runs_and_ends(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            done = subprocess.run(
                [sys.executable, str(ROOT / "gui_app.py"), schedule.FLAG],
                env={**os.environ, "NAUKRI_DATA_DIR": folder},
                capture_output=True,
                text=True,
                timeout=60,
            )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue(re.search("daily run is off", done.stdout + done.stderr))


if __name__ == "__main__":
    unittest.main()
