"""One-time interactive login helper using the user's real local browser over CDP."""

from __future__ import annotations

import logging
import sys
import time

from playwright.sync_api import Page

import config
from core.browser import export_session_snapshot, open_browser, verify_session

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)


def _looks_logged_in_passively(page: Page) -> bool:
    """Check current page URL/DOM for logged-in signals WITHOUT navigating away."""
    current_url = (page.url or "").lower()
    if "/mnjuser/" in current_url:
        return True
    if (
        "naukri.com" in current_url
        and "/nlogin" not in current_url
        and "accounts.google" not in current_url
        and "login" not in current_url
    ):
        auth_selectors = [
            ".nI-gNb-drawer__icon",
            "a[href*='mnjuser/profile']",
            ".view-profile-wrapper",
            "div[class*='userProfile']",
        ]
        for selector in auth_selectors:
            try:
                if page.locator(selector).first.is_visible(timeout=500):
                    return True
            except Exception:
                continue
    return False


def run_interactive_login(timeout_seconds: int = 600) -> bool:
    """
    Open your real local Chrome/Edge, navigate to Naukri login, and wait
    for you to sign in manually (Email+OTP, Google, or any method).

    The browser session is saved to data/browser_profile/ so all future
    headless runs stay logged in automatically.
    """
    config.ensure_runtime_dirs()
    print("\n=== Naukri One-Time Login Setup (Your Local Browser) ===")
    print(f"Persistent profile saved to: {config.BROWSER_PROFILE_DIR}")
    print()
    print("Steps:")
    print("  1. Your local Chrome/Edge will open automatically.")
    print("  2. Log in to Naukri (Email + OTP, Google Sign-In, etc.).")
    print("  3. Once you can see your Naukri homepage or profile, this script")
    print("     detects it, saves your session, and exits. You do NOT need to")
    print("     close the browser yourself.")
    print()

    with open_browser(headless=False) as (context, page):
        if verify_session(page):
            export_session_snapshot(context)
            print("Already logged in! Session is fresh and saved.")
            return True

        page.goto(config.NAUKRI_LOGIN_URL, wait_until="domcontentloaded")
        deadline = time.time() + timeout_seconds

        while time.time() < deadline:
            if page.is_closed():
                print("Browser window closed before login completed.")
                return False

            if _looks_logged_in_passively(page):
                # Give Naukri's cookies/IndexedDB a moment to settle after login
                time.sleep(3.0)
                export_session_snapshot(context)
                print(f"\nLogin detected! Persistent session saved to: {config.BROWSER_PROFILE_DIR}")
                print(f"Session snapshot also written to:             {config.SESSION_FILE}")
                print("\nYou can now run:  .venv\\Scripts\\python.exe main.py --dry-run --limit 3 --headed")
                return True

            time.sleep(1.5)

        print(f"\nTimed out after {timeout_seconds}s. Please run save_session.py again and log in faster.")
        return False


if __name__ == "__main__":
    success = run_interactive_login()
    sys.exit(0 if success else 1)
