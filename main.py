"""Main orchestrator for Naukri Auto-Apply local background service."""

from __future__ import annotations

import argparse
import html
import logging
import random
import sys
import time
from collections import Counter
from functools import partial

import config
from core.applier import BLOCKED_RUN_MESSAGE, BLOCKED_STREAK_LIMIT, safe_apply_to_job
from core.browser import SessionExpiredError, SiteBlockedError, has_saved_profile, open_browser, verify_session
from core.job_scraper import collect_jobs
from core.notifier import build_skipped_external_sections, send_summary_notification, setup_logging
from core.profile_refresher import refresh_profile
from core.questionnaire import QuestionnaireSolver, extract_resume_text
from core.tracker import JobTracker
from save_session import run_interactive_login

logger = logging.getLogger(__name__)


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Naukri Auto-Apply Local Background Service")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Test search, filtering, and forms without submitting.")
    mode.add_argument("--live", action="store_true", help="Submit real applications, overriding the saved dry-run setting.")
    parser.add_argument("--limit", type=int, default=None, help="Override max applications for this run.")
    parser.add_argument("--force", action="store_true", help="Run even if today's scheduled run already completed.")
    parser.add_argument("--login", action="store_true", help="Open visible browser for one-time Naukri login.")
    parser.add_argument("--headed", action="store_true", help="Show the browser window during this run.")
    parser.add_argument("--skip-refresh", action="store_true", help="Skip profile headline refresh step.")
    parser.add_argument("--verbose", action="store_true", help="Enable debug logging.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config.ensure_runtime_dirs()
    setup_logging(verbose=args.verbose)

    if args.login:
        return 0 if run_interactive_login() else 1

    dry_run = bool(args.dry_run or (config.DRY_RUN and not args.live))
    tracker = JobTracker()

    # Once-per-calendar-day guard for Task Scheduler (daily + unlock triggers)
    if not dry_run and not args.force and tracker.has_completed_run_today():
        logger.info("Naukri Auto-Apply already completed today (%s); exiting.", tracker.today_key())
        return 0

    remaining_quota = tracker.remaining_daily_quota(config.DAILY_CAP)
    if not dry_run and remaining_quota <= 0:
        logger.info("Daily cap (%d) already reached for %s; exiting.", config.DAILY_CAP, tracker.today_key())
        tracker.mark_run_completed(status="completed", dry_run=False)
        return 0

    run_limit = remaining_quota if args.limit is None else max(0, min(args.limit, remaining_quota if not dry_run else args.limit))
    if run_limit == 0:
        logger.info("Application limit is 0; nothing to do.")
        return 0

    # Prompt interactive login on very first run when attached to a terminal
    if not has_saved_profile():
        if sys.stdin is not None and sys.stdin.isatty():
            logger.info("No saved browser profile found. Launching one-time login prompt...")
            if not run_interactive_login():
                return 1
        else:
            msg = "No saved Naukri profile found. Run `python save_session.py` once to log in."
            logger.error(msg)
            send_summary_notification("Naukri Auto-Apply: Login Required", msg)
            return 1

    tracker.mark_run_started(dry_run=dry_run)
    counts: Counter[str] = Counter()
    headless = config.HEADLESS and not args.headed

    try:
        with open_browser(headless=headless) as (_context, page):
            tracker.recover_interrupted()
            if not verify_session(page):
                raise SessionExpiredError("Session expired — re-run `python save_session.py` to log in again.")

            if config.ENABLE_PROFILE_REFRESH and not args.skip_refresh:
                refresh_profile(page, dry_run=dry_run)

            listings = collect_jobs(page)
            logger.info("Total unique jobs scraped across queries: %d", len(listings))

            candidates = [job for job in listings if not tracker.already_processed(job.job_id)]
            logger.info("New candidate jobs after deduplication: %d", len(candidates))

            solver = QuestionnaireSolver()
            resume_text = extract_resume_text(config.RESUME_PATH) if config.RESUME_MATCH_FILTER_ENABLED else ""
            if config.RESUME_MATCH_FILTER_ENABLED and not resume_text.strip():
                logger.warning("Resume match filter is enabled, but no readable resume was found at %s; filter disabled for this run.", config.RESUME_PATH)
            applied_or_tested = 0
            blocked_streak = 0
            applied_jobs: list[tuple[str, str, str]] = []
            skipped_external_jobs: list[tuple[str, str, str]] = []

            for job in candidates:
                if applied_or_tested >= run_limit:
                    break

                details = {"job_id": job.job_id, "title": job.title, "company": job.company, "url": job.url, "query": job.query}
                outcome = safe_apply_to_job(
                    page,
                    job,
                    solver,
                    dry_run=dry_run,
                    resume_text=resume_text,
                    match_filter_enabled=config.RESUME_MATCH_FILTER_ENABLED,
                    match_threshold=config.RESUME_MATCH_THRESHOLD,
                    on_submit=partial(tracker.begin_application, **details),
                )
                counts[outcome.status] += 1
                tracker.record_job(**details, status=outcome.status, reason=outcome.reason)

                blocked_streak = blocked_streak + 1 if outcome.status == "blocked" else 0
                if blocked_streak >= BLOCKED_STREAK_LIMIT:
                    raise SiteBlockedError(BLOCKED_RUN_MESSAGE)

                if outcome.status in ("applied", "unconfirmed", "dry_run"):
                    applied_or_tested += 1
                    if outcome.status != "unconfirmed":
                        applied_jobs.append((job.title, job.company, job.url))
                    if applied_or_tested < run_limit:
                        delay = random.uniform(2.0, 4.0) if dry_run else random.uniform(
                            config.MIN_DELAY_SECONDS, config.MAX_DELAY_SECONDS
                        )
                        logger.info("Waiting %.1fs before next application...", delay)
                        time.sleep(delay)
                elif outcome.status == "skipped_external":
                    skipped_external_jobs.append((job.title, job.company, job.url))

        tracker.mark_run_completed(status="completed", dry_run=dry_run)
    except SessionExpiredError as exc:
        logger.error("%s", exc)
        tracker.mark_run_completed(status="session_expired", dry_run=dry_run)
        send_summary_notification("Naukri Auto-Apply: Login Required", str(exc))
        return 2
    except Exception as exc:
        logger.exception("Fatal error during Naukri Auto-Apply run: %s", exc)
        tracker.mark_run_completed(status="failed", dry_run=dry_run)
        send_summary_notification("Naukri Auto-Apply: Run Failed", str(exc))
        return 1

    mode_label = "DRY-RUN" if dry_run else "LIVE"
    today_applied = tracker.get_today_applied_count()
    breakdown = dict(counts)
    summary = (
        f"Mode: {mode_label}\n"
        f"Date: {tracker.today_key()}\n"
        f"Today's Total Applied: {today_applied} / {config.DAILY_CAP}\n"
        f"Run Breakdown: {breakdown}"
    )
    if applied_jobs:
        summary += "\n\nApplied Jobs:\n" + "\n".join(
            f"- {title} @ {company} ({url})" for title, company, url in applied_jobs
        )

    html_lines = [
        f"<p><strong>Mode:</strong> {html.escape(mode_label)}<br>"
        f"<strong>Date:</strong> {html.escape(tracker.today_key())}<br>"
        f"<strong>Today's Total Applied:</strong> {today_applied} / {config.DAILY_CAP}<br>"
        f"<strong>Run Breakdown:</strong> {html.escape(str(breakdown))}</p>"
    ]
    if applied_jobs:
        items = "".join(
            f'<li>{html.escape(title)} @ {html.escape(company)} — '
            f'<a href="{html.escape(url, quote=True)}">Job Link</a></li>'
            for title, company, url in applied_jobs
        )
        html_lines.append(f"<p><strong>Applied Jobs:</strong></p><ul>{items}</ul>")
    plain_skipped, html_skipped = build_skipped_external_sections(skipped_external_jobs)
    summary += plain_skipped
    if html_skipped:
        html_lines.append(html_skipped)
    html_summary = "\n".join(html_lines)

    logger.info("Run finished.\n%s", summary)
    send_summary_notification(f"Naukri Auto-Apply ({mode_label}) Summary", summary, html_body=html_summary)
    return 0


if __name__ == "__main__":
    sys.exit(main())
