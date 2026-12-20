"""Runs the search-and-apply automation in the background for the desktop app."""

from __future__ import annotations

import html
import logging
import random
import re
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
    launch_login_browser,
    open_browser,
    verify_session,
)
from core.job_export import status_label
from core.job_scraper import JobListing, collect_jobs
from core.notifier import build_skipped_external_sections, send_summary_notification
from core.portals.base import DEFAULT_PORTAL_ID, JobPortal, SearchConfig, check_title_relevance
from core.portals.registry import get_portal, is_implemented_portal, portal_display_name
from core.profile_refresher import refresh_profile
from core.questionnaire import QuestionnaireSolver, build_candidate_context, extract_resume_text
from core.resume_matcher import BATCH_SIZE, quick_score, score_jobs, score_key
from core.stopping import STOP, RunStopped, check_stop, pause
from core.tracker import CAP_STATUSES, JobTracker, applied_on, record_platform

logger = logging.getLogger(__name__)

NOT_LOGGED_IN = "You are not logged in to Naukri. Log in, close the login window, then start again."

# Checking only reads a page, so it waits less than the pause between applications.
CHECK_DELAY = (3.0, 6.0)
# How many jobs to check for each application the run may send, and the fewest to check at all.
CHECKS_PER_APPLICATION = 3
FEWEST_CHECKS = 30


def _not_logged_in_message(portal: JobPortal) -> str:
    if portal.capabilities.id == DEFAULT_PORTAL_ID:
        return NOT_LOGGED_IN
    return f"You are not logged in to {portal.capabilities.display_name}. Log in, close the login window, then start again."


def _enabled_portals() -> list[JobPortal]:
    """Return implemented portals enabled in config (always falling back to Naukri)."""
    chosen = [pid for pid in config.ENABLED_PORTALS if is_implemented_portal(pid)]
    return [get_portal(pid) for pid in chosen] if chosen else [get_portal(DEFAULT_PORTAL_ID)]


def _resolve_portals(portal_ids: list[str] | None = None) -> list[JobPortal]:
    """Resolve an explicit list of portal IDs (or default to enabled portals)."""
    if portal_ids is None:
        return _enabled_portals()
    chosen = list(dict.fromkeys(str(pid).strip().lower() for pid in portal_ids if is_implemented_portal(str(pid))))
    if not chosen:
        raise ValueError("Choose at least one available job portal to run.")
    return [get_portal(pid) for pid in chosen]


def _portal_limits(portal: JobPortal, *, default_refresh: bool | None = None) -> dict[str, Any]:
    cap = portal.capabilities
    return config.get_portal_limits(
        cap.id,
        default_cap=cap.default_daily_cap,
        default_delay=cap.default_delay_range,
        supports_refresh=cap.supports_profile_refresh,
        default_refresh=default_refresh,
    )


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
        self._portals_run: list[str] = [DEFAULT_PORTAL_ID]
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()

    # ── Control ───────────────────────────────────────────────────────────────
    def start(self, dry_run: bool, portals: list[str] | None = None) -> None:
        selected = _resolve_portals(portals)
        selected_ids = [p.capabilities.id for p in selected]
        if any(p.capabilities.discovery_mode != "feed" for p in selected) and not config.SEARCH_QUERIES:
            raise ValueError("Add at least one job keyword under Search & limits first.")
        if not dry_run:
            total_cap = sum(_portal_limits(p)["daily_cap"] for p in selected)
            total_remaining = sum(
                self.tracker.remaining_daily_quota(_portal_limits(p)["daily_cap"], platform=p.capabilities.id)
                for p in selected
            )
            if total_remaining <= 0:
                raise ValueError(f"You have reached today's limit of {total_cap} applications.")
        with self._lock:
            login_thread = self._thread if self.state == "login" else None
            if login_thread is not None:
                self.stop_event.set()
        if login_thread is not None:
            login_thread.join(timeout=10.0)
            if login_thread.is_alive():
                raise ValueError("Closing the login browser window. Try again in a moment.")
        self._launch("running", lambda: self._run(dry_run, portals=selected_ids))

    def stop(self) -> None:
        with self._lock:
            if self.state in ("login", "checking"):
                self.stop_event.set()
                return
            if self.state != "running":
                return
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

            def _schedule_close() -> None:
                task = loop.create_task(page._impl_obj.close(run_before_unload=False, reason="Stop was pressed"))
                task.add_done_callback(lambda t: t.exception() if not t.cancelled() else None)

            loop.call_soon_threadsafe(_schedule_close)
        except (AttributeError, RuntimeError) as exc:
            logger.debug("The run will stop after the current page load: %s", exc)

    def open_login(self, portal_id: str = DEFAULT_PORTAL_ID) -> None:
        """Open the login window for one portal and automatically verify once sign-in finishes."""
        portal = get_portal(portal_id)
        self._require_idle()

        def login_and_verify() -> None:
            if portal.capabilities.login_mode == "plain_browser":
                proc = launch_login_browser(portal.capabilities.login_url)
                while proc.poll() is None:
                    if self.stop_event.wait(0.25):
                        proc.terminate()
                        try:
                            proc.wait(timeout=3)
                        except Exception:
                            proc.kill()
                        return
                if not self.stop_event.is_set():
                    with self._lock:
                        self.state = "checking"
                    self._check_login(portal)
                return

            verified = False
            with open_browser(headless=False) as (_context, page):
                page.goto(portal.capabilities.login_url, wait_until="domcontentloaded")
                while not self.stop_event.is_set():
                    try:
                        # Waiting through the page is what lets Playwright notice that its address changed.
                        page.wait_for_timeout(500)
                    except PlaywrightError:
                        break  # the user closed the window
                    if not verified and self._is_portal_logged_in_url(portal, page.url):
                        verified = True
                        self.tracker.set_session(True, platform=portal.capabilities.id)
                        self.note("success", f"Connected to {portal.capabilities.display_name}")
            if not self.stop_event.is_set() and not verified:
                with self._lock:
                    self.state = "checking"
                self._check_login(portal)

        self._launch("login", login_and_verify)

    def check_login(self, portal_id: str = DEFAULT_PORTAL_ID) -> None:
        portal = get_portal(portal_id)
        self._launch("checking", lambda: self._check_login(portal))

    @staticmethod
    def _is_portal_logged_in_url(portal: JobPortal, url: str) -> bool:
        if portal.capabilities.id == DEFAULT_PORTAL_ID:
            return is_naukri_url(url) and not is_login_page_url(url)
        return portal.is_portal_url(url) and not portal.is_login_url(url)

    def note(self, kind: str, text: str) -> None:
        """Add a line to Live activity. Kinds: info, success, skip, error."""
        with self._lock:
            self._notes += 1
            note_id = self._notes
        self.activity.append({"id": note_id, "time": datetime.now().isoformat(timespec="seconds"), "kind": kind, "text": text})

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
            with self._lock:
                self.stop_event.clear()
                self.state = "idle"

    def _fail(self, message: str) -> None:
        logger.error("%s", message)
        self.message = message
        self.note("error", message)

    def _check_login(self, portal: JobPortal | None = None) -> None:
        target = portal or get_portal(DEFAULT_PORTAL_ID)
        with open_browser(headless=False) as (_context, page):
            self._verify(page, target)

    def _verify(self, page: Any, portal: JobPortal | None = None) -> None:
        target = portal or get_portal(DEFAULT_PORTAL_ID)
        logged_in = verify_session(page) if target.capabilities.id == DEFAULT_PORTAL_ID else target.verify_session(page)
        self.tracker.set_session(logged_in, platform=target.capabilities.id)
        if not logged_in:
            raise SessionExpiredError(_not_logged_in_message(target))
        self.note("success", f"Connected to {target.capabilities.display_name}")

    # ── The run ───────────────────────────────────────────────────────────────
    def run_here(
        self,
        dry_run: bool,
        *,
        limit: int | None = None,
        headless: bool | None = None,
        refresh: bool | None = None,
        portals: list[str] | None = None,
    ) -> None:
        """Do one run and wait for it, for the command line and scheduled runs. `error` says if it failed."""
        with self._lock:
            self.stop_event.clear()
            self.message = ""
            self.error = None
            self.state = "running"
        self._guard(lambda: self._run(dry_run, limit=limit, headless=headless, refresh=refresh, portals=portals))

    def wait_for_summary(self, seconds: float = 60.0) -> None:
        """Let the summary finish sending before the program ends."""
        if self._summary:
            self._summary.join(seconds)

    def _run(
        self,
        dry_run: bool,
        *,
        limit: int | None = None,
        headless: bool | None = None,
        refresh: bool | None = None,
        portals: list[str] | None = None,
    ) -> None:
        self.dry_run = dry_run
        self.counts = Counter()
        self.scanned = 0
        self._started = datetime.now().isoformat(timespec="seconds")
        selected = _resolve_portals(portals)
        self._portals_run = [p.capabilities.id for p in selected]
        status = "failed"
        self.note("info", f"Run started ({'dry run' if dry_run else 'live apply'})")
        logger.info("=== Run started (dry_run=%s, portals=%s) ===", dry_run, self._portals_run)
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
                portals=selected,
            )
            status = "stopped" if self.stop_event.is_set() else "completed"
        except SessionExpiredError:
            if len(self._portals_run) == 1:
                self.tracker.set_session(False, platform=self._portals_run[0])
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
            "portals": list(self._portals_run),
        }

    def _search_and_apply(
        self,
        dry_run: bool,
        *,
        limit: int | None,
        headless: bool,
        refresh: bool,
        portals: list[JobPortal] | None = None,
    ) -> None:
        selected = portals if portals is not None else _enabled_portals()
        search_cfg = SearchConfig.from_config()
        resume_text = extract_resume_text(config.RESUME_PATH)
        profile_text = build_candidate_context("")
        if resume_text and profile_text:
            resume_text = f"{resume_text}\n\n{profile_text}"
        elif not resume_text:
            resume_text = profile_text
        match_filter = config.RESUME_MATCH_FILTER_ENABLED
        if match_filter and not resume_text.strip():
            match_filter = False
            self.note("error", "Resume match is off for this run: no readable resume or profile details")
        solver = QuestionnaireSolver()

        with open_browser(headless=headless) as (context, page):
            # Holding the browser profile proves no other run is active.
            self.tracker.recover_interrupted()
            self.tracker.begin_run(self._progress())
            self._page = page
            remaining_override = limit
            multi = len(selected) > 1
            attempted = 0
            portal_errors: list[Exception] = []
            for portal in selected:
                check_stop()
                limits = _portal_limits(portal, default_refresh=refresh)
                pid = portal.capabilities.id
                portal_limit = limits["daily_cap"] if dry_run else self.tracker.remaining_daily_quota(limits["daily_cap"], platform=pid)
                if remaining_override is not None:
                    portal_limit = min(portal_limit, remaining_override)
                if portal_limit <= 0:
                    self.note("info", f"Skipping {portal.capabilities.display_name}: daily limit already reached")
                    continue

                attempted += 1
                self._blocked_streak = 0
                before_done = sum(self.counts[s] for s in (*CAP_STATUSES, "dry_run"))
                try:
                    self._run_portal(
                        page,
                        portal,
                        search_cfg,
                        resume_text,
                        match_filter,
                        solver,
                        dry_run=dry_run,
                        run_limit=portal_limit,
                        limits=limits,
                        refresh=refresh,
                    )
                except (SessionExpiredError, SiteBlockedError) as exc:
                    if not multi:
                        raise
                    # Isolate portal auth/block failures so remaining enabled portals still complete.
                    if isinstance(exc, SessionExpiredError):
                        self.tracker.set_session(False, platform=pid)
                    portal_errors.append(exc)
                    logger.warning("Stopping %s leg early: %s", portal.capabilities.display_name, exc)
                    self.note("error", f"{portal.capabilities.display_name}: {exc}")
                    continue
                except PlaywrightError as exc:
                    if not multi or self.stop_event.is_set():
                        raise
                    portal_errors.append(exc)
                    logger.warning("Skipping %s after browser tab closed or failed: %s", portal.capabilities.display_name, exc)
                    self.note("error", f"Skipped {portal.capabilities.display_name}: browser tab closed or failed.")
                    try:
                        if getattr(page, "is_closed", lambda: False)() and context is not None:
                            page = context.new_page()
                            page.set_default_timeout(20_000)
                            self._page = page
                    except Exception:
                        # Entire browser was closed by the user; stop cleanly.
                        raise RuntimeError("Browser window was closed.") from exc
                    continue

                used_here = sum(self.counts[s] for s in (*CAP_STATUSES, "dry_run")) - before_done
                if remaining_override is not None:
                    remaining_override = max(0, remaining_override - used_here)
                    if remaining_override <= 0:
                        break

            # Surface total multi-portal failure instead of reporting a silent success / exit code 0.
            if attempted and len(portal_errors) == attempted:
                if all(isinstance(err, SessionExpiredError) for err in portal_errors):
                    raise SessionExpiredError("All enabled portals need you to log in again.")
                raise portal_errors[0]

    def _run_portal(
        self,
        page: Any,
        portal: JobPortal,
        search_cfg: SearchConfig,
        resume_text: str,
        match_filter: bool,
        solver: QuestionnaireSolver,
        *,
        dry_run: bool,
        run_limit: int,
        limits: dict[str, Any],
        refresh: bool,
    ) -> None:
        pid = portal.capabilities.id
        self._verify(page, portal)
        if refresh and portal.capabilities.supports_profile_refresh and limits["enable_profile_refresh"]:
            self._refresh_profile(page, portal, dry_run)

        if pid == DEFAULT_PORTAL_ID:
            jobs = collect_jobs(page, should_stop=self.stop_event.is_set)
        else:
            jobs = portal.collect_jobs(page, search_cfg, should_stop=self.stop_event.is_set)
        check_stop()
        self.scanned += len(jobs)
        self.note("info", f"Found {len(jobs)} fresh jobs on {portal.capabilities.display_name}" if len(self._portals_run) > 1 else f"Found {len(jobs)} fresh jobs")

        # Skip already handled jobs, user-excluded companies/titles, and cross-portal duplicates before opening detail pages.
        new: list[JobListing] = []
        excluded_companies = [c.strip().lower() for c in getattr(config, "EXCLUDED_COMPANIES", []) if c.strip()]
        excluded_words = [w.strip().lower() for w in getattr(config, "EXCLUDED_TITLE_WORDS", []) if w.strip()]
        def _matches_term(term: str, text: str) -> bool:
            if not term or not text:
                return False
            # Word-boundary matching for short/single terms prevents 'intern' matching 'Internal Tools'.
            pattern = r"(?<!\w)" + re.escape(term) + r"(?!\w)"
            return bool(re.search(pattern, text))

        for job in jobs:
            if self.tracker.already_processed(job.job_id, platform=pid):
                continue
            comp_low = (job.company or "").lower()
            title_low = (job.title or "").lower()
            blocked_company = next((c for c in excluded_companies if _matches_term(c, comp_low)), None)
            if blocked_company is not None:
                self._finish(job, ApplyOutcome("skipped_filtered", f"Skipped company filter: {blocked_company}"))
                continue
            blocked_word = next((w for w in excluded_words if _matches_term(w, title_low)), None)
            if blocked_word is not None:
                self._finish(job, ApplyOutcome("skipped_filtered", f"Skipped title filter: {blocked_word}"))
                continue
            title_skip = check_title_relevance(job.title, search_cfg.queries)
            if title_skip is not None:
                self._finish(job, ApplyOutcome("skipped_filtered", title_skip))
                continue
            duplicate = self.tracker.find_cross_portal_duplicate(job.company, job.title, pid)
            if duplicate is not None:
                other = portal_display_name(record_platform(duplicate))
                when = str(applied_on(duplicate) or duplicate.get("timestamp") or "")[:10]
                detail = f"Already applied on {other} on {when}" if when else f"Already applied on {other}"
                self._finish(job, ApplyOutcome("skipped_cross_portal_duplicate", detail))
                continue
            new.append(job)

        # The daily limit should go to the best matches, not to whichever jobs the portal listed first.
        new.sort(key=lambda job: quick_score(resume_text, job), reverse=True)
        if match_filter:
            candidates = self._match(page, portal, new, resume_text, run_limit, solver)
        else:
            candidates = [Candidate(job) for job in new]
        self._apply(
            page,
            portal,
            candidates,
            solver,
            dry_run,
            run_limit,
            delay_range=(limits["min_delay_seconds"], limits["max_delay_seconds"]),
        )

    def _refresh_profile(self, page: Any, portal: JobPortal, dry_run: bool) -> None:
        """Refresh the portal profile. The run goes on if that fails, but the user is told."""
        pid = portal.capabilities.id
        name = portal.capabilities.display_name
        try:
            if pid == DEFAULT_PORTAL_ID:
                worked = bool(refresh_profile(page, dry_run=dry_run))
            else:
                worked = bool(portal.refresh_profile(page, dry_run=dry_run))
        except PlaywrightError as exc:
            check_stop()
            if getattr(page, "is_closed", lambda: False)() or "has been closed" in str(exc).lower():
                raise
            logger.warning("%s profile refresh failed: %s", name, exc)
            worked = False
        except Exception as exc:
            check_stop()  # Stop closes the page, which looks like a page error
            logger.warning("%s profile refresh failed: %s", name, exc)
            worked = False
        if not worked:
            self.note("error", f"Your {name} profile could not be refreshed. The run continues.")
        elif not dry_run:
            self.note("success", f"{name} profile refreshed")
        if not dry_run:  # a dry run changes nothing, so it says nothing about the last real refresh
            self.tracker.set_refresh(worked, platform=pid)

    def _match(
        self,
        page: Any,
        portal: JobPortal,
        jobs: list[JobListing],
        resume_text: str,
        run_limit: int,
        solver: QuestionnaireSolver,
    ) -> list[Candidate]:
        """Compare jobs with the resume and return the ones that match well enough, best first."""
        pid = portal.capabilities.id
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
            outcome = check_job(page, job) if pid == DEFAULT_PORTAL_ID else portal.check_job(page, job)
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

    def _apply(
        self,
        page: Any,
        portal: JobPortal,
        candidates: list[Candidate],
        solver: QuestionnaireSolver,
        dry_run: bool,
        run_limit: int,
        *,
        delay_range: tuple[float, float] | None = None,
    ) -> None:
        """Apply to the candidates in order until this portal's limit is reached."""
        pid = portal.capabilities.id
        waiting = False
        done_here = 0
        for candidate in candidates:
            if done_here >= run_limit:
                self.note("info", f"Reached the limit of {run_limit} for this run")
                break
            if waiting:
                low, high = delay_range if delay_range is not None else (config.MIN_DELAY_SECONDS, config.MAX_DELAY_SECONDS)
                # Waits like human_delay, but pressing Stop ends it at once.
                self.stop_event.wait(random.uniform(low, high))
            if self.stop_event.is_set():
                break
            job = candidate.job
            if dry_run and candidate.checked:
                # Its Apply button was seen minutes ago, so opening the page again would tell us nothing new.
                reason = f"[{candidate.score}% Match] {candidate.checked.reason}"
                self._finish(job, ApplyOutcome("dry_run", reason, candidate.score, candidate.checked.description))
                done_here += 1
                continue
            on_submit = partial(self.tracker.begin_application, **self._details(job))
            if pid == DEFAULT_PORTAL_ID:
                outcome = safe_apply_to_job(
                    page,
                    job,
                    solver,
                    dry_run=dry_run,
                    match_score=candidate.score,
                    on_submit=on_submit,
                )
            else:
                outcome = portal.apply_to_job(
                    page,
                    job,
                    solver,
                    dry_run=dry_run,
                    match_score=candidate.score,
                    on_submit=on_submit,
                )
            self._finish(job, outcome)
            if outcome.status in (*CAP_STATUSES, "dry_run"):
                done_here += 1
            waiting = True

    @staticmethod
    def _details(job: JobListing) -> dict[str, str]:
        return {
            "job_id": job.job_id,
            "title": job.title,
            "company": job.company,
            "url": job.url,
            "query": job.query,
            "platform": job.platform,
            "external_job_id": job.external_job_id,
        }

    def _finish(self, job: JobListing, outcome: ApplyOutcome) -> None:
        """Write down what happened to a job and tell the user. Ends the portal leg if it keeps refusing."""
        if outcome.status == "ai_limit" and not self.counts["ai_limit"]:
            self.note("error", "Gemini limit reached. Jobs that need AI are listed under Action required for you to apply.")
        self.counts[outcome.status] += 1
        self._processed.append((job, outcome.status))
        self.tracker.record_job(
            **self._details(job), status=outcome.status, reason=outcome.reason, run=self._progress(), description=outcome.description
        )
        logger.info("[%s] %s: %s @ %s (%s)", job.platform, status_label(outcome.status), job.title, job.company, outcome.reason)
        kind = {"applied": "success", "dry_run": "success", "failed": "error", "blocked": "error"}.get(outcome.status, "skip")
        prefix = f"[{portal_display_name(job.platform)}] " if len(self._portals_run) > 1 else ""
        self.note(kind, f"{prefix}{status_label(outcome.status)}: {job.title}, {job.company}")

        self._blocked_streak = self._blocked_streak + 1 if outcome.status == "blocked" else 0
        if self._blocked_streak >= BLOCKED_STREAK_LIMIT:
            if job.platform == DEFAULT_PORTAL_ID:
                raise SiteBlockedError(BLOCKED_RUN_MESSAGE)
            raise SiteBlockedError(f"{portal_display_name(job.platform)} is refusing access, so that portal was stopped. Wait a while before trying again.")

    @staticmethod
    def _send_summary(processed: list[tuple[JobListing, str]], counts: Counter[str], scanned: int, dry_run: bool) -> None:
        email = config.SMTP_USER and config.SMTP_PASSWORD and config.NOTIFY_EMAIL_TO
        if not (email or (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID)):
            return
        lines = [f"Date: {datetime.now():%Y-%m-%d %H:%M}", f"Mode: {'Dry run' if dry_run else 'Live apply'}", f"Jobs scanned: {scanned}"]
        lines += [f"{status_label(status)}: {count}" for status, count in counts.most_common()]
        body = "\n".join(lines)
        html_body = f"<p>{'<br>'.join(html.escape(line) for line in lines)}</p>"
        for status, heading in (("applied", "Applied"), ("unconfirmed", "Not confirmed, please check on the portal")):
            jobs = [job for job, outcome in processed if outcome == status]
            if jobs:
                body += f"\n\n{heading}:\n" + "\n".join(f"- [{portal_display_name(j.platform)}] {j.title} @ {j.company} ({j.url})" for j in jobs)
                items = "".join(
                    f'<li>[{html.escape(portal_display_name(j.platform))}] {html.escape(j.title)} @ {html.escape(j.company)}: <a href="{html.escape(j.url, quote=True)}">Job link</a></li>'
                    for j in jobs
                )
                html_body += f"<p><strong>{heading}</strong></p><ul>{items}</ul>"
        external = [(f"[{portal_display_name(job.platform)}] {job.title}", job.company, job.url) for job, outcome in processed if outcome == "skipped_external"]
        plain_skipped, html_skipped = build_skipped_external_sections(external)
        subject = (
            f"Job Assistant dry run: {counts['dry_run']} ready"
            if dry_run
            else f"Job Assistant run summary: {counts['applied']} applied"
        )
        send_summary_notification(subject, body + plain_skipped, html_body=html_body + html_skipped)
