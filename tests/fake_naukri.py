"""A stand-in for Naukri that remembers, on disk, which applications it received.

Run as a program, it starts a live run and ends the process abruptly at a chosen step.
"""

from __future__ import annotations

import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import MagicMock, patch

import config
from core import browser, runner
from core.job_scraper import JobListing
from core.questionnaire import ResolutionResult
from core.tracker import JobTracker

JOBS = [JobListing(str(i), f"Dev {i}", "Acme", "", "", f"https://www.naukri.com/job-{i}", "q") for i in (1, 2, 3)]
left_at: list[float] = []  # when each run was done with the browser, before the browser closed
RADIO = "<input type=radio name=a id=y><label for=y>Yes</label>"


def received() -> list[str]:
    path = config.DATA_DIR / "received.txt"
    return path.read_text().split() if path.exists() else []


def respond(route) -> None:
    name = route.request.url.rsplit("/", 1)[-1]
    if name.startswith("send-"):
        with (config.DATA_DIR / "received.txt").open("a") as fh:
            fh.write(name[5:] + "\n")
        route.fulfill(body="ok")
        return
    if not name.startswith("job-"):
        route.fulfill(content_type="text/html", body="<title>Profile</title>")
        return
    job = name[4:]
    send = f"fetch('/send-{job}').then(() => document.getElementById('apply-button').innerText = 'Applied')"
    questions = (
        f'<div class="chatbot_Drawer" id="d" style="display:none"><p class="msg">Do you know Python?</p>{RADIO}'
        f'<button onclick="this.parentNode.remove();{send}">Save</button></div>'
    )
    label, click, extra = "Apply", send, ""
    if job in received():
        label, click = "Applied", ""
    elif job == "2":  # this one asks a question first
        click, extra = "document.getElementById('d').style.display='block'", questions
    route.fulfill(content_type="text/html", body=f'<title>Job</title><button id="apply-button" onclick="{click}">{label}</button>{extra}')


@contextmanager
def connected(handler=respond, solver=None):
    """Send every page the automation opens to the stand-in."""
    if solver is None:
        solver = MagicMock()
        solver.solve.return_value = ResolutionResult("Yes", "llm", 90.0)
    original = browser.open_browser

    @contextmanager
    def routed(headless: bool = True):
        with original(headless=True) as (context, page):
            context.route("**/*", handler)
            try:
                yield context, page
            finally:
                left_at.append(time.monotonic())

    with (
        patch.object(runner, "open_browser", routed),
        patch.object(runner, "collect_jobs", return_value=JOBS),
        patch.object(runner, "QuestionnaireSolver", return_value=solver),
        patch.multiple(config, SEARCH_QUERIES=["Dev"], ENABLE_PROFILE_REFRESH=False, RESUME_MATCH_FILTER_ENABLED=False, GMAIL_ADDRESS="", MIN_DELAY_SECONDS=0, MAX_DELAY_SECONDS=0),
    ):
        yield


def run_until(last_step: int) -> None:
    """Every wait and every save is a step. Exit code 0 means the run finished before `last_step`."""
    steps = 0

    def step(*_args) -> None:
        nonlocal steps
        steps += 1
        if steps == last_step:
            os._exit(9)

    save = JobTracker.save

    def save_between_steps(self) -> None:
        step()
        save(self)
        step()

    def pause(_seconds: float) -> None:
        step()
        runner_page = automation._page
        if runner_page:
            runner_page.wait_for_timeout(150)
        step()

    tracker = JobTracker()
    automation = runner.AutomationRunner(tracker)
    with connected(), patch.object(JobTracker, "save", save_between_steps), patch.object(browser, "pause", pause):
        automation._run(False)
    print(steps)


if __name__ == "__main__":
    Path(config.DATA_DIR).mkdir(parents=True, exist_ok=True)
    run_until(int(sys.argv[1]))
