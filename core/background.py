"""One run without the window, for the daily schedule and the command line. Uses the same run as the app."""

from __future__ import annotations

import logging

import config
from core.browser import SessionExpiredError, has_saved_profile
from core.notifier import send_summary_notification, setup_logging
from core.runner import AutomationRunner, _enabled_portals, _portal_limits
from core.tracker import JobTracker

logger = logging.getLogger(__name__)

NO_LOGIN = "You have not logged in yet. Open the app and sign in from Automation status on the Dashboard."


def run_once(
    *, dry_run: bool, limit: int | None = None, headless: bool | None = None, refresh: bool | None = None, force: bool = False
) -> int:
    """Do one run. Returns 0 when it finished or had nothing to do, 2 when a login is needed, 1 for other failures."""
    tracker = JobTracker()
    if not dry_run and not force and tracker.has_completed_run_today():
        logger.info("A live run already finished today, so there is nothing to do.")
        return 0
    if limit is not None and limit <= 0:
        logger.info("The limit is 0, so there is nothing to do.")
        return 0
    portals = _enabled_portals()
    if not dry_run:
        total_cap = sum(_portal_limits(p)["daily_cap"] for p in portals)
        total_remaining = sum(
            tracker.remaining_daily_quota(_portal_limits(p)["daily_cap"], platform=p.capabilities.id)
            for p in portals
        )
        if total_remaining <= 0:
            logger.info("Today's limit of %d applications is already used.", total_cap)
            tracker.mark_run_completed()
            return 0
    if not config.SEARCH_QUERIES:
        feed_only = [p for p in portals if p.capabilities.discovery_mode == "feed"]
        if not feed_only:
            return _failed("Add at least one job keyword under Search & limits first.", 1)
        logger.warning("No job keywords configured; running feed-only portals (%s).", ", ".join(p.capabilities.display_name for p in feed_only))
        portals = feed_only
    if not has_saved_profile():
        return _failed(NO_LOGIN, 2)

    runner = AutomationRunner(tracker)
    tracker.mark_run_started(dry_run=dry_run)
    runner.run_here(dry_run, limit=limit, headless=headless, refresh=refresh, portals=[p.capabilities.id for p in portals])
    if runner.error is None:
        tracker.mark_run_completed(dry_run=dry_run)
        runner.wait_for_summary()
        return 0
    needs_login = isinstance(runner.error, SessionExpiredError)
    tracker.mark_run_completed(status="session_expired" if needs_login else "failed", dry_run=dry_run)
    return _failed(runner.message, 2 if needs_login else 1)


def _failed(message: str, code: int) -> int:
    """Nobody is watching a background run, so say what went wrong by email or Telegram too, when set up."""
    logger.error("%s", message)
    send_summary_notification("Naukri Job Assistant: the run did not finish", message, problem=True)
    return code


def run_scheduled() -> int:
    """The run the daily schedule starts. It is a dry run unless the user chose live applying for the schedule."""
    config.ensure_runtime_dirs()
    setup_logging()
    cfg = config.load_user_config()
    if config.SETTINGS_LOAD_FAILED or not cfg.get("schedule_enabled"):
        logger.warning("The daily run is off or your settings could not be read, so nothing was started.")
        return 0
    try:
        return run_once(dry_run=cfg.get("schedule_live") is not True)
    except Exception as exc:
        logger.exception("The daily run failed: %s", exc)
        return _failed("Something went wrong. Open the app to see your job history.", 1)
