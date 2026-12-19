"""Command line runner: one run with the saved settings, without the window."""

from __future__ import annotations

import argparse
import sys

import config
from core.background import run_once
from core.browser import has_saved_profile
from core.notifier import setup_logging
from core.portals.registry import list_portals
from save_session import run_interactive_login


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    choices = [p.capabilities.id for p in list_portals()]
    parser = argparse.ArgumentParser(description="Search your enabled job portals and apply once, without the window")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Test search, filtering, and forms without submitting.")
    mode.add_argument("--live", action="store_true", help="Submit real applications, overriding the saved dry-run setting.")
    parser.add_argument("--limit", type=int, default=None, help="Apply to at most this many jobs in this run.")
    parser.add_argument("--force", action="store_true", help="Run even if a live run already finished today.")
    parser.add_argument("--login", action="store_true", help="Open a visible browser to log in to a portal once.")
    parser.add_argument(
        "--portal",
        default="naukri",
        choices=[*choices, "all"],
        help="Portal for --login (or 'all' for enabled portals).",
    )
    parser.add_argument("--headed", action="store_true", help="Show the browser window during this run.")
    parser.add_argument("--skip-refresh", action="store_true", help="Skip the profile headline refresh.")
    parser.add_argument("--verbose", action="store_true", help="Write more detail to the log.")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    config.ensure_runtime_dirs()
    setup_logging(verbose=args.verbose)

    if args.login:
        targets = list(config.ENABLED_PORTALS) if args.portal == "all" else [args.portal]
        results = [run_interactive_login(pid) for pid in targets]
        return 0 if all(results) else 1
    if not has_saved_profile() and sys.stdin is not None and sys.stdin.isatty() and not run_interactive_login():
        return 1
    return run_once(
        dry_run=bool(args.dry_run or (config.DRY_RUN and not args.live)),
        limit=args.limit,
        headless=False if args.headed else None,
        refresh=False if args.skip_refresh else None,
        force=args.force,
    )


if __name__ == "__main__":
    sys.exit(main())
