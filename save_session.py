"""One-time login helper: opens a normal browser window, then checks the saved session."""

from __future__ import annotations

import argparse
import logging
import sys

import config
from core.browser import launch_login_browser, open_browser, verify_session
from core.portals.base import DEFAULT_PORTAL_ID
from core.portals.registry import get_portal, list_portals
from core.tracker import JobTracker

logger = logging.getLogger(__name__)


def run_interactive_login(portal_id: str = DEFAULT_PORTAL_ID) -> bool:
    """Let the user log in by hand, wait for them to close the window, then verify the session."""
    portal = get_portal(portal_id)
    pid = portal.capabilities.id
    name = portal.capabilities.display_name

    print(f"\n=== {name} login ===")
    print(f"1. A browser window will open on the {name} login page.")
    print("2. Log in as usual. Your password is never seen by this app.")
    print("3. Close that browser window when you are done.\n")

    launch_login_browser(url=portal.capabilities.login_url).wait()
    with open_browser(headless=False) as (_context, page):
        logged_in = verify_session(page) if pid == DEFAULT_PORTAL_ID else portal.verify_session(page)

    try:
        JobTracker().set_session(logged_in, platform=pid)
    except OSError as exc:
        logger.debug("Could not persist %s session flag: %s", pid, exc)

    if logged_in:
        print(f"Logged in to {name}. The session is saved in: {config.BROWSER_PROFILE_DIR}")
        print("Next: python main.py --dry-run --limit 3 --headed")
    else:
        print(f"You are not logged in to {name} yet. Run this again and log in before closing the window.")
    return logged_in


def _parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    choices = [p.capabilities.id for p in list_portals()]
    parser = argparse.ArgumentParser(description="Open a browser to log in to a job portal once")
    parser.add_argument(
        "--portal",
        default=DEFAULT_PORTAL_ID,
        choices=[*choices, "all"],
        help="Portal to sign in to (default: naukri; use 'all' for every enabled portal).",
    )
    return parser.parse_args(argv)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    args = _parse_args()
    targets = list(config.ENABLED_PORTALS) if args.portal == "all" else [args.portal]
    ok = all([run_interactive_login(pid) for pid in targets])
    sys.exit(0 if ok else 1)
