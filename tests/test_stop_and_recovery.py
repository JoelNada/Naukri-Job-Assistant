"""Stop must act at once, and ending the app at any moment must lose nothing and never apply twice."""

from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import config
from core import questionnaire
from core.questionnaire import QuestionnaireSolver
from core.runner import AutomationRunner
from core.tracker import JobTracker
from tests import fake_naukri

ROOT = Path(__file__).resolve().parent.parent


class TestStop(unittest.TestCase):
    # The promise is 2 seconds on an ordinary PC until the run does nothing more. Shared test machines get longer.
    # Chrome then closes, which took up to 12 seconds on a busy PC and is not in the app's hands.
    LIMIT = 10.0 if os.getenv("CI") else 2.0

    def setUp(self) -> None:
        config.ensure_runtime_dirs()
        for path in (config.APPLIED_JOBS_FILE, config.DATA_DIR / "received.txt"):
            path.unlink(missing_ok=True)
            self.addCleanup(path.unlink, missing_ok=True)
        self.runner = AutomationRunner(JobTracker())

    def stop_when(self, ready, **connection) -> float:
        """Start a live run, press Stop once `ready()`, and return how long it took to end."""
        with fake_naukri.connected(**connection):
            self.runner.start(False)
            deadline = time.monotonic() + 20
            while not ready():
                self.assertLess(time.monotonic(), deadline, "the run never got that far")
                time.sleep(0.01)
            pressed = time.monotonic()
            self.runner.stop()
            self.runner._thread.join(30)
        self.assertFalse(self.runner._thread.is_alive(), "the browser never closed")
        took = fake_naukri.left_at[-1] - pressed
        if os.getenv("SHOW_TIMES"):
            print(f"{self.id().rsplit('.', 1)[-1]}: {took:.2f}s")
        self.assertEqual((self.runner.state, self.runner.message), ("idle", ""))
        self.assertEqual(JobTracker().get_runs()[0]["status"], "stopped")
        self.assertLess(took, self.LIMIT)
        return took

    def stop_while_loading(self, part: str) -> None:
        waiting: list[str] = []

        def respond(route) -> None:
            if part in route.request.url:
                waiting.append(route.request.url)  # and never answer
            else:
                fake_naukri.respond(route)

        self.stop_when(lambda: waiting, handler=respond)
        self.assertEqual(fake_naukri.received(), [])

    def test_while_the_login_check_is_loading(self) -> None:
        self.stop_while_loading("profile")

    def test_while_a_job_is_loading(self) -> None:
        self.stop_while_loading("job-")

    def test_before_apply_is_clicked(self) -> None:
        opened: list[str] = []

        def respond(route) -> None:
            fake_naukri.respond(route)
            if "job-" in route.request.url:
                opened.append(route.request.url)

        self.stop_when(lambda: opened, handler=respond)
        self.assertEqual((fake_naukri.received(), JobTracker().data["jobs"]), ([], {}))

    def test_just_after_apply_is_clicked(self) -> None:
        self.stop_when(self.runner.tracker.is_applying)
        self.assertEqual(fake_naukri.received(), ["1"])
        self.assertEqual(JobTracker().get_job("1")["status"], "applied")

    def test_while_the_ai_is_answering(self) -> None:
        asked: list[str] = []

        def generate_content(**_kwargs):
            asked.append("question")
            time.sleep(8)
            return SimpleNamespace(text="Yes")

        client = SimpleNamespace(models=SimpleNamespace(generate_content=generate_content))
        with patch.object(questionnaire, "create_genai_client", return_value=client):
            self.stop_when(lambda: asked, solver=QuestionnaireSolver(gemini_api_key="test"))
        self.assertEqual(fake_naukri.received(), ["1"])
        self.assertEqual(JobTracker().get_job("2")["status"], "unconfirmed")


class TestRecovery(unittest.TestCase):
    """Ends the process at a step, starts again, and compares the history with what Naukri received."""

    # Around each click and save. Set ALL_STEPS=1 to try every one, which takes several minutes.
    STEPS = (3, 9, 10, 11, 12, 13, 14, 20, 24, 28)

    def run_child(self, folder: str, step: int) -> subprocess.CompletedProcess[str]:
        env = {**os.environ, "NAUKRI_TEST_DATA_DIR": folder, "PYTHONPATH": str(ROOT)}
        return subprocess.run([sys.executable, "-m", "tests.fake_naukri", str(step)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=300)

    def test_ending_the_app_at_any_step(self) -> None:
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
            finished = self.run_child(folder, 0)
            self.assertEqual(finished.returncode, 0, finished.stderr)
            total = int(finished.stdout.split()[-1])
        self.assertGreaterEqual(total, max(self.STEPS))

        for step in range(1, total + 1) if os.getenv("ALL_STEPS") else self.STEPS:
            with self.subTest(step=step), tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
                history = Path(folder) / "data" / config.APPLIED_JOBS_FILE.name
                before = JobTracker(history)
                before.record_job(job_id="old", title="Old", company="Acme", url="u", query="q", status="applied")
                self.assertEqual(self.run_child(folder, step).returncode, 9)

                received = history.with_name("received.txt")
                sent = received.read_text().split() if received.exists() else []
                crashed = JobTracker(history)
                crashed.recover_interrupted()
                known = {job for job, record in crashed.data["jobs"].items() if record["status"] in ("applied", "unconfirmed")}
                self.assertLessEqual({"old", *sent}, known, "an application was sent but not written down")

                deadline = time.monotonic() + 10
                again = self.run_child(folder, 0)
                while again.returncode and "still open" in again.stderr and time.monotonic() < deadline:
                    time.sleep(0.5)  # the browser of the ended app is still closing
                    again = self.run_child(folder, 0)
                self.assertEqual(again.returncode, 0, again.stderr)
                self.assertEqual(sorted(received.read_text().split()), ["1", "2", "3"], "each job exactly once")
                final = JobTracker(history)
                self.assertEqual({record["status"] for record in final.data["jobs"].values()}, {"applied"})
                self.assertEqual(final.data["open"], {})


if __name__ == "__main__":
    unittest.main()
