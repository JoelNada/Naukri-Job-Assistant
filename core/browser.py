"""Launches the user's installed Chrome/Edge with a dedicated profile.

Login uses a plain browser window with no automation attached. Automation runs reopen the same
profile over Playwright's private pipe, so no debugging port is ever exposed to other programs.
"""

from __future__ import annotations

import logging
import os
import platform
import random
import subprocess
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator
from urllib.parse import urlsplit

from playwright.sync_api import BrowserContext, Page, sync_playwright

import config
from core.stopping import pause

logger = logging.getLogger(__name__)


class SessionExpiredError(RuntimeError):
    """The user is not logged in to Naukri; the run must stop."""


class SiteBlockedError(RuntimeError):
    """Naukri refused access; the run must stop instead of retrying."""


class ProfileInUseError(RuntimeError):
    """Another browser window is still using the assistant's profile."""


PROFILE_IN_USE_MESSAGE = (
    "The assistant's browser window is still open. "
    "Finish logging in, close that window, then try again."
)


def human_delay(min_seconds: float | None = None, max_seconds: float | None = None) -> None:
    """Sleep for a randomized interval to keep the request rate low. Stop ends it at once."""
    low = config.ACTION_MIN_DELAY if min_seconds is None else min_seconds
    high = config.ACTION_MAX_DELAY if max_seconds is None else max_seconds
    if high < low:
        high = low
    pause(random.uniform(low, high))


def find_local_browser_executable() -> str | None:
    """Locate an installed Chrome or Edge executable on Windows, Linux, or macOS."""
    if config.LOCAL_BROWSER_PATH and Path(config.LOCAL_BROWSER_PATH).exists():
        return config.LOCAL_BROWSER_PATH

    if platform.system() == "Windows":
        local_app_data = os.getenv("LOCALAPPDATA", "")
        candidates = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            str(Path(local_app_data) / "Google" / "Chrome" / "Application" / "chrome.exe") if local_app_data else "",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ]
    else:
        candidates = [
            "/usr/bin/google-chrome",
            "/usr/bin/google-chrome-stable",
            "/opt/google/chrome/google-chrome",
            "/usr/bin/chromium-browser",
            "/usr/bin/chromium",
            "/snap/bin/chromium",
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ]

    for path in candidates:
        if path and Path(path).exists():
            return path
    return None


def browser_name() -> str | None:
    """Return the name of the browser the app will use, or None when neither is installed."""
    exe = find_local_browser_executable()
    if not exe:
        return None
    return "Microsoft Edge" if "msedge" in exe.lower() else "Google Chrome"


def _require_browser_executable() -> str:
    exe = find_local_browser_executable()
    if not exe:
        raise RuntimeError("Google Chrome or Microsoft Edge was not found. Please install one of them.")
    return exe


def _detect_proxy() -> str:
    """Return corporate proxy URL from environment if set, else empty string."""
    if config.HTTP_PROXY:
        return config.HTTP_PROXY
    for var in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        val = os.getenv(var, "").strip()
        if val:
            return val
    return ""


def _is_pid_alive(pid: int) -> bool:
    """Return True if a process with the given PID is currently running."""
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True


def _cleanup_stale_singleton_files(profile_dir: Path) -> None:
    """Remove stale Chromium Singleton* files left behind after an unclean exit."""
    for name in ("SingletonLock", "SingletonCookie", "SingletonSocket"):
        path = profile_dir / name
        if os.path.lexists(path):
            try:
                path.unlink()
            except OSError:
                pass


def is_profile_in_use() -> bool:
    """Return True while a browser process holds the assistant's profile."""
    if platform.system() != "Windows":
        lock = config.BROWSER_PROFILE_DIR / "SingletonLock"
        if not os.path.lexists(lock):
            return False
        try:
            target = os.readlink(lock)
            pid_str = target.rsplit("-", 1)[-1]
            pid = int(pid_str)
        except (OSError, ValueError):
            return True
        if _is_pid_alive(pid):
            return True
        logger.info("Removing stale browser profile lock for dead PID %s", pid)
        _cleanup_stale_singleton_files(config.BROWSER_PROFILE_DIR)
        return False
    lockfile = config.BROWSER_PROFILE_DIR / "lockfile"
    if not lockfile.exists():
        return False
    try:
        os.close(os.open(lockfile, os.O_RDWR))
        return False
    except FileNotFoundError:
        return False
    except OSError:
        return True


def launch_login_browser(url: str | None = None) -> subprocess.Popen:
    """Open a normal browser window on the assistant's profile so the user can log in."""
    config.ensure_runtime_dirs()
    if is_profile_in_use():
        raise ProfileInUseError(PROFILE_IN_USE_MESSAGE)
    cmd = [
        _require_browser_executable(),
        f"--user-data-dir={config.BROWSER_PROFILE_DIR}",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    if platform.system() == "Linux":
        cmd.append("--password-store=basic")
    proxy = _detect_proxy()
    if proxy:
        cmd.append(f"--proxy-server={proxy}")
    cmd.append(url or config.NAUKRI_LOGIN_URL)
    logger.info("Opening the login browser window.")
    return subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


@contextmanager
def open_browser(headless: bool = True) -> Iterator[tuple[BrowserContext, Page]]:
    """Open the assistant's own browser profile for a run and always close it afterwards."""
    config.ensure_runtime_dirs()
    exe = _require_browser_executable()
    if is_profile_in_use():
        raise ProfileInUseError(PROFILE_IN_USE_MESSAGE)

    proxy = _detect_proxy()
    with sync_playwright() as pw:
        logger.info("Launching local browser (headless=%s)", headless)
        context = pw.chromium.launch_persistent_context(
            user_data_dir=str(config.BROWSER_PROFILE_DIR),
            executable_path=exe,
            headless=headless,
            viewport={"width": 1366, "height": 768},
            proxy={"server": proxy} if proxy else None,
        )
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.set_default_timeout(20_000)
            yield context, page
        finally:
            context.close()


def has_saved_profile() -> bool:
    """Return True when the persistent browser profile directory has stored state."""
    if not config.BROWSER_PROFILE_DIR.exists():
        return False
    return any(config.BROWSER_PROFILE_DIR.iterdir())


def is_login_page_url(url: str) -> bool:
    """Return True if the URL indicates Naukri's login wall."""
    lowered = (url or "").lower()
    return "/nlogin" in lowered or "login" in lowered.split("?")[0].rstrip("/").split("/")[-1:]


def is_naukri_url(url: str) -> bool:
    """Return True for a page on Naukri itself, not one that only mentions it, like Google's sign-in page."""
    host = (urlsplit(url or "").hostname or "").lower()
    return host == "naukri.com" or host.endswith(".naukri.com")


def is_access_denied(page: Page, status: int | None = None) -> bool:
    """Return True when Naukri refused the request rather than serving the page."""
    return status in (403, 429) or "access denied" in (page.title() or "").lower()


def verify_session(page: Page) -> bool:
    """Open the profile page, which only logged-in users can reach, and confirm we stayed on it."""
    logger.info("Verifying Naukri session at %s", config.NAUKRI_PROFILE_URL)
    response = page.goto(config.NAUKRI_PROFILE_URL, wait_until="domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=10_000)
    except Exception:
        logger.debug("Profile page kept loading; checking its address anyway.")

    if is_access_denied(page, response.status if response else None):
        raise SiteBlockedError("Naukri refused access. Wait before trying again, and check the site in your browser.")

    path = page.url.lower().split("?")[0]
    if is_login_page_url(page.url) or "/mnjuser/" not in path:
        logger.warning("Not logged in to Naukri.")
        return False
    logger.info("Naukri session verified.")
    return True
