"""Runs the search-and-apply automation in the background for the desktop app."""

from __future__ import annotations

import html
import logging
import random
import threading
from collections import Counter, deque
from datetime import datetime
from functools import partial
from typing import Any

import config
from core.applier import BLOCKED_RUN_MESSAGE, BLOCKED_STREAK_LIMIT, safe_apply_to_job
from core.browser import (
    ProfileInUseError,
    SessionExpiredError,
    SiteBlockedError,
    is_login_page_url,
    launch_login_browser,
    open_browser,
    verify_session,
)
from core.job_export import status_label
from core.job_scraper import JobListing, collect_jobs
from core.notifier import build_skipped_external_sections, send_summary_notification
from core.profile_refresher import refresh_profile
from core.questionnaire import QuestionnaireSolver, build_candidate_context, extract_resume_text
from core.stopping import STOP, RunStopped, check_stop
from core.tracker import CAP_STATUSES, JobTracker

logger = logging.getLogger(__name__)

NOT_LOGGED_IN = "You are not logged in to Naukri. Log in, close the login window, then start again."


class AutomationRunner:
    """Owns the one background task the app may have: a run, a login window, or a login check."""

    def __init__(self, tracker: JobTracker) -> None:
        self.tracker = tracker
        self.state = "idle"  # idle, running, stopping, login, checking
        self.dry_run = True
        self.message = ""  # why the last task stopped early, for the user
        self.counts: Counter[str] = Counter()
        self.scanned = 0
        self.activity: deque[dict[str, Any]] = deque(maxlen=200)
        self._notes = 0
        self.stop_event = STOP
        self._page: Any = None
        self._started = ""
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    # ── Control ───────────────────────────────────────────────────────────────
    def start(self, dry_run: bool) -> None:
        if not config.SEARCH_QUERIES:
            raise ValueError("Add at least one job keyword under Search & limits first.")
        if not dry_run and self.tracker.remaining_daily_quota(config.DAILY_CAP) <= 0:
            raise ValueError(f"You have reached today's limit of {config.DAILY_CAP} applications.")
        self._launch("running", lambda: self._run(dry_run))

    def stop(self) -> None:
        if self.state == "login":
            self.stop_event.set()
        elif self.state == "running":
            self.state = "stopping"
            self.stop_event.set()
            self.note("info", "Stopping")
            self._close_page()

    def _close_page(self) -> None:
        """End a page load the run is waiting for, unless an application was just sent and needs its answer."""
        page = self._page
        if page is None or self.tracker.is_applying():
            return
        try:
            # Playwright belongs to the run's thread, so ask that thread's event loop to do it. This uses its
            # internals: TestStop fails if an update changes them.
            loop = page._loop
            loop.call_soon_threadsafe(lambda: loop.create_task(page._impl_obj.close(run_before_unload=False, reason="Stop was pressed")))
        except (AttributeError, RuntimeError) as exc:
            logger.debug("The run will stop after the current page load: %s", exc)

    def open_login(self) -> None:
        """Open the login window and automatically close it once login succeeds."""
        self._require_idle()

        def login_and_verify() -> None:
            with open_browser(headless=False) as (_context, page):
                page.goto(config.NAUKRI_LOGIN_URL, wait_until="domcontentloaded")
                while not self.stop_event.is_set():
                    if page.is_closed():
                        break
                    url = (page.url or "").lower()
                    if "naukri.com" in url and not is_login_page_url(url):
                        self.state = "checking"
                        self._verify(page)
                        return
                    if self.stop_event.wait(0.5):
                        return
            if not self.stop_event.is_set():
                self.state = "checking"
                self._check_login()

        self._launch("login", login_and_verify)

    def check_login(self) -> None:
        self._launch("checking", self._check_login)

    def note(self, kind: str, text: str) -> None:
        """Add a line to Live activity. Kinds: info, success, skip, error."""
        self._notes += 1
        self.activity.append({"id": self._notes, "time": datetime.now().isoformat(timespec="seconds"), "kind": kind, "text": text})

    def _require_idle(self) -> None:
        if self._thread and self._thread.is_alive():
            raise ValueError("Something is already running. Wait for it to finish or stop it first.")

    def _launch(self, state: str, task: Any) -> None:
        with self._lock:
            self._require_idle()
            self.stop_event.clear()
            self.message = ""
            self.state = state
            self._thread = threading.Thread(target=self._guard, args=(task,), daemon=True)
            self._thread.start()

    def _guard(self, task: Any) -> None:
        """Always return to idle, whatever goes wrong, and keep the reason for the user."""
        try:
            task()
        except RunStopped:
            pass
        except (SessionExpiredError, SiteBlockedError, ProfileInUseError) as exc:
            self._fail(str(exc))
        except Exception as exc:
            logger.exception("Background task failed: %s", exc)
            self._fail("Something went wrong. Open Automation to see the log.")
        finally:
            self.stop_event.clear()
            self.state = "idle"

    def _fail(self, message: str) -> None:
        logger.error("%s", message)
        self.message = message
        self.note("error", message)

    def _check_login(self) -> None:
        with open_browser(headless=False) as (_context, page):
            self._verify(page)

    def _verify(self, page: Any) -> None:
        logged_in = verify_session(page)
        self.tracker.set_session(logged_in)
        if not logged_in:
            raise SessionExpiredError(NOT_LOGGED_IN)
        self.note("success", "Connected to Naukri")

    # ── The run ───────────────────────────────────────────────────────────────
    def _run(self, dry_run: bool) -> None:
        self.dry_run = dry_run
        self.counts = Counter()
        self.scanned = 0
        self._started = datetime.now().isoformat(timespec="seconds")
        status = "failed"
        self.note("info", f"Run started ({'dry run' if dry_run else 'live apply'})")
        logger.info("=== Run started (dry_run=%s) ===", dry_run)
        processed: list[tuple[JobListing, str]] = []
        try:
            self._search_and_apply(dry_run, processed)
            status = "stopped" if self.stop_event.is_set() else "completed"
        except SessionExpiredError:
            self.tracker.set_session(False)
            raise
        except (Exception, RunStopped) as exc:
            # Stopping closes the page, so whatever the run was waiting for fails.
            if not self.stop_event.is_set():
                raise
            logger.debug("Stopped while waiting: %s", exc)
            status = "stopped"
        finally:
            self._page = None
            self.tracker.add_run({**self._progress(), "status": status})
        self.note(
            "success" if status == "completed" else "info",
            f"Run {status}: {self.counts['dry_run' if dry_run else 'applied']} {'ready to apply' if dry_run else 'applied'}, {self.scanned} scanned",
        )
        logger.info("=== Run %s: %s ===", status, dict(self.counts))
        # Sent in the background: a slow mail server must not keep the app busy after the run.
        threading.Thread(target=self._send_summary, args=(processed, self.counts, self.scanned), daemon=True).start()

    def _progress(self) -> dict[str, Any]:
        return {
            "started_at": self._started,
            "finished_at": datetime.now().isoformat(timespec="seconds"),
            "dry_run": self.dry_run,
            "scanned": self.scanned,
            "counts": dict(self.counts),
        }

    def _search_and_apply(self, dry_run: bool, processed: list[tuple[JobListing, str]]) -> None:
        run_limit = config.DAILY_CAP if dry_run else self.tracker.remaining_daily_quota(config.DAILY_CAP)
        match_filter = config.RESUME_MATCH_FILTER_ENABLED
        resume_text = ""
        if match_filter:
            resume_text = extract_resume_text(config.RESUME_PATH) or build_candidate_context("")
            if not resume_text.strip():
                self.note("error", "Resume match is off for this run: no readable resume or profile details")
        solver = QuestionnaireSolver()

        with open_browser(headless=config.HEADLESS) as (_context, page):
            # Holding the browser profile proves no other run is active.
            self.tracker.recover_interrupted()
            self.tracker.begin_run(self._progress())
            self._page = page
            check_stop()
            self._verify(page)

            if config.ENABLE_PROFILE_REFRESH and not self.stop_event.is_set():
                try:
                    refresh_profile(page, dry_run=dry_run)
                except Exception as exc:
                    logger.warning("Profile refresh skipped due to error: %s", exc)

            jobs = collect_jobs(page, should_stop=self.stop_event.is_set)
            self.scanned = len(jobs)
            self.note("info", f"Found {len(jobs)} fresh jobs")

            blocked_streak = 0
            limit_noted = False
            for job in jobs:
                if self.stop_event.is_set():
                    break
                if sum(self.counts[s] for s in (*CAP_STATUSES, "dry_run")) >= run_limit:
                    self.note("info", f"Reached the limit of {run_limit} for this run")
                    break
                if self.tracker.already_processed(job.job_id):
                    continue

                details = {"job_id": job.job_id, "title": job.title, "company": job.company, "url": job.url, "query": job.query}
                outcome = safe_apply_to_job(
                    page,
                    job,
                    solver,
                    dry_run=dry_run,
                    resume_text=resume_text,
                    match_filter_enabled=match_filter,
                    match_threshold=config.RESUME_MATCH_THRESHOLD,
                    on_submit=partial(self.tracker.begin_application, **details),
                )
                self.counts[outcome.status] += 1
                processed.append((job, outcome.status))
                self.tracker.record_job(**details, status=outcome.status, reason=outcome.reason, run=self._progress(), description=outcome.description)
                if outcome.status == "ai_limit" and not limit_noted:
                    limit_noted = True
                    self.note("error", "Gemini limit reached. Jobs that need AI are listed under Action required for you to apply.")
                logger.info("%s: %s @ %s (%s)", status_label(outcome.status), job.title, job.company, outcome.reason)
                kind = {"applied": "success", "dry_run": "success", "failed": "error", "blocked": "error"}.get(outcome.status, "skip")
                self.note(kind, f"{status_label(outcome.status)}: {job.title}, {job.company}")

                blocked_streak = blocked_streak + 1 if outcome.status == "blocked" else 0
                if blocked_streak >= BLOCKED_STREAK_LIMIT:
                    raise SiteBlockedError(BLOCKED_RUN_MESSAGE)
                # Waits like human_delay, but pressing Stop ends it at once.
                self.stop_event.wait(random.uniform(config.MIN_DELAY_SECONDS, config.MAX_DELAY_SECONDS))

    @staticmethod
    def _send_summary(processed: list[tuple[JobListing, str]], counts: Counter[str], scanned: int) -> None:
        if not (config.SMTP_USER and config.SMTP_PASSWORD and config.NOTIFY_EMAIL_TO):
            return
        lines = [f"Date: {datetime.now():%Y-%m-%d %H:%M}", f"Jobs scanned: {scanned}"]
        lines += [f"{status_label(status)}: {count}" for status, count in counts.most_common()]
        body = "\n".join(lines)
        html_body = f"<p>{'<br>'.join(html.escape(line) for line in lines)}</p>"
        for status, heading in (("applied", "Applied"), ("unconfirmed", "Not confirmed, please check on Naukri")):
            jobs = [job for job, outcome in processed if outcome == status]
            if jobs:
                body += f"\n\n{heading}:\n" + "\n".join(f"- {j.title} @ {j.company} ({j.url})" for j in jobs)
                items = "".join(
                    f'<li>{html.escape(j.title)} @ {html.escape(j.company)}: <a href="{html.escape(j.url, quote=True)}">Job link</a></li>'
                    for j in jobs
                )
                html_body += f"<p><strong>{heading}</strong></p><ul>{items}</ul>"
        external = [(job.title, job.company, job.url) for job, outcome in processed if outcome == "skipped_external"]
        plain_skipped, html_skipped = build_skipped_external_sections(external)
        send_summary_notification(
            f"Naukri run summary: {counts['applied']} applied", body + plain_skipped, html_body=html_body + html_skipped
        )
