"""Runs the search-and-apply automation in the background for the desktop app."""

from __future__ import annotations

import html
import logging
import random
import threading
from collections import Counter, deque
from dataclasses import dataclass
from datetime import datetime
from functools import partial
from typing import Any

from playwright.sync_api import Error as PlaywrightError

import config
from core.ai import AI_LIMIT_MESSAGE, GATE, AiLimitError
from core.applier import BLOCKED_RUN_MESSAGE, BLOCKED_STREAK_LIMIT, ApplyOutcome, check_job, safe_apply_to_job
from core.browser import (
    ProfileInUseError,
    SessionExpiredError,
    SiteBlockedError,
    is_login_page_url,
    is_naukri_url,
    open_browser,
    verify_session,
)
from core.job_export import status_label
from core.job_scraper import JobListing, collect_jobs
from core.notifier import build_skipped_external_sections, send_summary_notification
from core.profile_refresher import refresh_profile
from core.questionnaire import QuestionnaireSolver, build_candidate_context, extract_resume_text
from core.resume_matcher import BATCH_SIZE, quick_score, score_jobs, score_key
from core.stopping import STOP, RunStopped, check_stop, pause
from core.tracker import CAP_STATUSES, JobTracker

logger = logging.getLogger(__name__)

NOT_LOGGED_IN = "You are not logged in to Naukri. Log in, close the login window, then start again."

# Checking only reads a page, so it waits less than the pause between applications.
CHECK_DELAY = (3.0, 6.0)
# How many jobs to check for each application the run may send, and the fewest to check at all.
CHECKS_PER_APPLICATION = 3
FEWEST_CHECKS = 30


@dataclass(frozen=True)
class Candidate:
    """A job to apply to, with its resume match and what was read from its page, when known."""

    job: JobListing
    score: int | None = None
    checked: ApplyOutcome | None = None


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
        self.error: BaseException | None = None  # what ended the last task early
        self._page: Any = None
        self._processed: list[tuple[JobListing, str]] = []
        self._blocked_streak = 0
        self._summary: threading.Thread | None = None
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
                    try:
                        # Waiting through the page is what lets Playwright notice that its address changed.
                        page.wait_for_timeout(500)
                    except PlaywrightError:
                        break  # the user closed the window
                    if is_naukri_url(page.url) and not is_login_page_url(page.url):
                        self.state = "checking"
                        self._verify(page)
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
            self.error = None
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
            self.error = exc
            self._fail(str(exc))
        except Exception as exc:
            self.error = exc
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
    def run_here(self, dry_run: bool, *, limit: int | None = None, headless: bool | None = None, refresh: bool | None = None) -> None:
        """Do one run and wait for it, for the command line and scheduled runs. `error` says if it failed."""
        self.message = ""
        self.error = None
        self.state = "running"
        self._guard(lambda: self._run(dry_run, limit=limit, headless=headless, refresh=refresh))

    def wait_for_summary(self, seconds: float = 60.0) -> None:
        """Let the summary finish sending before the program ends."""
        if self._summary:
            self._summary.join(seconds)

    def _run(self, dry_run: bool, *, limit: int | None = None, headless: bool | None = None, refresh: bool | None = None) -> None:
        self.dry_run = dry_run
        self.counts = Counter()
        self.scanned = 0
        self._started = datetime.now().isoformat(timespec="seconds")
        status = "failed"
        self.note("info", f"Run started ({'dry run' if dry_run else 'live apply'})")
        logger.info("=== Run started (dry_run=%s) ===", dry_run)
        self._processed = []
        self._blocked_streak = 0
        GATE.reset()
        GATE.on_wait = lambda seconds: self.note("info", f"Gemini asked to slow down. Trying again in {seconds:.0f} seconds.")
        try:
            self._search_and_apply(
                dry_run,
                limit=limit,
                headless=config.HEADLESS if headless is None else headless,
                refresh=config.ENABLE_PROFILE_REFRESH if refresh is None else refresh,
            )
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
        logger.info("=== Run %s: %s, %d Gemini requests ===", status, dict(self.counts), GATE.requests)
        # Sent in the background: a slow mail server must not keep the app busy after the run.
        self._summary = threading.Thread(target=self._send_summary, args=(self._processed, self.counts, self.scanned, dry_run), daemon=True)
        self._summary.start()

    def _progress(self) -> dict[str, Any]:
        return {
            "started_at": self._started,
            "finished_at": datetime.now().isoformat(timespec="seconds"),
            "dry_run": self.dry_run,
            "scanned": self.scanned,
            "counts": dict(self.counts),
        }

    def _search_and_apply(self, dry_run: bool, *, limit: int | None, headless: bool, refresh: bool) -> None:
        run_limit = config.DAILY_CAP if dry_run else self.tracker.remaining_daily_quota(config.DAILY_CAP)
        if limit is not None:
            run_limit = min(run_limit, limit)
        resume_text = extract_resume_text(config.RESUME_PATH) or build_candidate_context("")
        match_filter = config.RESUME_MATCH_FILTER_ENABLED
        if match_filter and not resume_text.strip():
            match_filter = False
            self.note("error", "Resume match is off for this run: no readable resume or profile details")
        solver = QuestionnaireSolver()

        with open_browser(headless=headless) as (_context, page):
            # Holding the browser profile proves no other run is active.
            self.tracker.recover_interrupted()
            self.tracker.begin_run(self._progress())
            self._page = page
            check_stop()
            self._verify(page)
            if refresh:
                self._refresh_profile(page, dry_run)

            jobs = collect_jobs(page, should_stop=self.stop_event.is_set)
            check_stop()
            self.scanned = len(jobs)
            self.note("info", f"Found {len(jobs)} fresh jobs")

            # The daily limit should go to the best matches, not to whichever jobs Naukri listed first.
            new = [job for job in jobs if not self.tracker.already_processed(job.job_id)]
            new.sort(key=lambda job: quick_score(resume_text, job), reverse=True)
            if match_filter:
                candidates = self._match(page, new, resume_text, run_limit, solver)
            else:
                candidates = [Candidate(job) for job in new]
            self._apply(page, candidates, solver, dry_run, run_limit)

    def _refresh_profile(self, page: Any, dry_run: bool) -> None:
        """Refresh the Naukri profile. The run goes on if that fails, but the user is told."""
        try:
            worked = bool(refresh_profile(page, dry_run=dry_run))
        except Exception as exc:
            check_stop()  # Stop closes the page, which looks like a page error
            logger.warning("Profile refresh failed: %s", exc)
            worked = False
        if not worked:
            self.note("error", "Your Naukri profile could not be refreshed. The run continues.")
        elif not dry_run:
            self.note("success", "Naukri profile refreshed")
        if not dry_run:  # a dry run changes nothing, so it says nothing about the last real refresh
            self.tracker.set_refresh(worked)

    def _match(self, page: Any, jobs: list[JobListing], resume_text: str, run_limit: int, solver: QuestionnaireSolver) -> list[Candidate]:
        """Compare jobs with the resume and return the ones that match well enough, best first."""
        key = score_key(resume_text)
        threshold = config.RESUME_MATCH_THRESHOLD
        matched: list[Candidate] = []
        unknown: list[JobListing] = []
        still_low = 0
        for job in jobs:
            known = self.tracker.get_score(key, job.job_id)
            if known is None:
                unknown.append(job)
            elif known[0] >= threshold:
                matched.append(Candidate(job, known[0]))
            else:
                still_low += 1
        if still_low:
            self.note("skip", f"{still_low} skipped: already checked, and below your {threshold}% minimum match")

        # The order comes from the search results, so the jobs left out are the least likely to match.
        checks = max(FEWEST_CHECKS, CHECKS_PER_APPLICATION * run_limit)
        if len(unknown) > checks:
            self.note("info", f"Checking the {checks} most promising jobs. {len(unknown) - checks} are left for the next run.")
            unknown = unknown[:checks]
        elif unknown:
            self.note("info", f"Checking {len(unknown)} jobs against your resume, then applying to the best first")

        batch: list[Candidate] = []
        for at, job in enumerate(unknown):
            if at:
                pause(random.uniform(*CHECK_DELAY))
            outcome = check_job(page, job)
            if outcome.status == "ready":
                self._blocked_streak = 0
                batch.append(Candidate(job, checked=outcome))
            else:
                self._finish(job, outcome)
            if batch and (len(batch) == BATCH_SIZE or at == len(unknown) - 1):
                try:
                    matched += self._score(batch, resume_text, key, threshold)
                except AiLimitError as exc:
                    solver.limit_hit = str(exc)
                    self._leave_for_user(batch + [Candidate(later) for later in unknown[at + 1 :]])
                    break
                batch = []
        return sorted(matched, key=lambda candidate: candidate.score or 0, reverse=True)

    def _score(self, batch: list[Candidate], resume_text: str, key: str, threshold: int) -> list[Candidate]:
        """Score checked jobs together, remember the scores and return the jobs that match well enough."""
        descriptions = [candidate.checked.description if candidate.checked else "" for candidate in batch]
        scores = score_jobs(resume_text, [(c.job, text) for c, text in zip(batch, descriptions)])
        self.tracker.save_scores(key, {c.job.job_id: (s.score, s.reason) for c, s in zip(batch, scores) if s.final})
        good = []
        for candidate, result, description in zip(batch, scores, descriptions):
            if result.score >= threshold:
                good.append(Candidate(candidate.job, result.score, candidate.checked))
            else:
                reason = f"{result.score}% match (< {threshold}%) — {result.reason}"
                self._finish(candidate.job, ApplyOutcome("skipped_low_match", reason, result.score, description))
        return good

    def _leave_for_user(self, candidates: list[Candidate]) -> None:
        """Gemini cannot score these today. List them for the user without opening any more pages."""
        reason = f"{AI_LIMIT_MESSAGE}: could not score the resume match. Apply yourself from Action required."
        for candidate in candidates:
            description = candidate.checked.description if candidate.checked else ""
            self._finish(candidate.job, ApplyOutcome("ai_limit", reason, description=description))

    def _apply(self, page: Any, candidates: list[Candidate], solver: QuestionnaireSolver, dry_run: bool, run_limit: int) -> None:
        """Apply to the candidates in order until the limit is reached."""
        waiting = False
        for candidate in candidates:
            if sum(self.counts[s] for s in (*CAP_STATUSES, "dry_run")) >= run_limit:
                self.note("info", f"Reached the limit of {run_limit} for this run")
                break
            if waiting:
                # Waits like human_delay, but pressing Stop ends it at once.
                self.stop_event.wait(random.uniform(config.MIN_DELAY_SECONDS, config.MAX_DELAY_SECONDS))
            if self.stop_event.is_set():
                break
            job = candidate.job
            if dry_run and candidate.checked:
                # Its Apply button was seen minutes ago, so opening the page again would tell us nothing new.
                reason = f"[{candidate.score}% Match] {candidate.checked.reason}"
                self._finish(job, ApplyOutcome("dry_run", reason, candidate.score, candidate.checked.description))
                continue
            outcome = safe_apply_to_job(
                page,
                job,
                solver,
                dry_run=dry_run,
                match_score=candidate.score,
                on_submit=partial(self.tracker.begin_application, **self._details(job)),
            )
            self._finish(job, outcome)
            waiting = True

    @staticmethod
    def _details(job: JobListing) -> dict[str, str]:
        return {"job_id": job.job_id, "title": job.title, "company": job.company, "url": job.url, "query": job.query}

    def _finish(self, job: JobListing, outcome: ApplyOutcome) -> None:
        """Write down what happened to a job and tell the user. Ends the run if Naukri keeps refusing."""
        if outcome.status == "ai_limit" and not self.counts["ai_limit"]:
            self.note("error", "Gemini limit reached. Jobs that need AI are listed under Action required for you to apply.")
        self.counts[outcome.status] += 1
        self._processed.append((job, outcome.status))
        self.tracker.record_job(
            **self._details(job), status=outcome.status, reason=outcome.reason, run=self._progress(), description=outcome.description
        )
        logger.info("%s: %s @ %s (%s)", status_label(outcome.status), job.title, job.company, outcome.reason)
        kind = {"applied": "success", "dry_run": "success", "failed": "error", "blocked": "error"}.get(outcome.status, "skip")
        self.note(kind, f"{status_label(outcome.status)}: {job.title}, {job.company}")

        self._blocked_streak = self._blocked_streak + 1 if outcome.status == "blocked" else 0
        if self._blocked_streak >= BLOCKED_STREAK_LIMIT:
            raise SiteBlockedError(BLOCKED_RUN_MESSAGE)

    @staticmethod
    def _send_summary(processed: list[tuple[JobListing, str]], counts: Counter[str], scanned: int, dry_run: bool) -> None:
        email = config.SMTP_USER and config.SMTP_PASSWORD and config.NOTIFY_EMAIL_TO
        if not (email or (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID)):
            return
        lines = [f"Date: {datetime.now():%Y-%m-%d %H:%M}", f"Mode: {'Dry run' if dry_run else 'Live apply'}", f"Jobs scanned: {scanned}"]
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
