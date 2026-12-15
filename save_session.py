"""One-time login helper: opens a normal browser window, then checks the saved session."""

from __future__ import annotations

import logging
import sys

import config
from core.browser import launch_login_browser, open_browser, verify_session

logger = logging.getLogger(__name__)


def run_interactive_login() -> bool:
    """Let the user log in by hand, wait for them to close the window, then verify the session."""
    print("\n=== Naukri login ===")
    print("1. A browser window will open on the Naukri login page.")
    print("2. Log in as usual. Your password is never seen by this app.")
    print("3. Close that browser window when you are done.\n")

    launch_login_browser().wait()
    with open_browser(headless=False) as (_context, page):
        logged_in = verify_session(page)

    if logged_in:
        print(f"Logged in. The session is saved in: {config.BROWSER_PROFILE_DIR}")
        print("Next: python main.py --dry-run --limit 3 --headed")
    else:
        print("You are not logged in yet. Run this again and log in before closing the window.")
    return logged_in


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    sys.exit(0 if run_interactive_login() else 1)
