"""Local browser manager supporting genuine local Chrome/Edge via CDP and Playwright fallback."""

from __future__ import annotations

import logging
import os
import random
import subprocess
import time
import urllib.request
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from playwright.sync_api import BrowserContext, Page, Playwright, sync_playwright
from playwright_stealth import Stealth

import config

logger = logging.getLogger(__name__)


def human_delay(min_seconds: float | None = None, max_seconds: float | None = None) -> None:
    """Sleep for a randomized human-like interval."""
    low = config.ACTION_MIN_DELAY if min_seconds is None else min_seconds
    high = config.ACTION_MAX_DELAY if max_seconds is None else max_seconds
    if high < low:
        high = low
    time.sleep(random.uniform(low, high))


def find_local_browser_executable() -> str | None:
    """Locate an installed genuine Chrome or Edge executable on Windows, Linux, or ChromeOS."""
    if config.LOCAL_BROWSER_PATH and Path(config.LOCAL_BROWSER_PATH).exists():
        return config.LOCAL_BROWSER_PATH

    import platform
    system = platform.system()

    if system == "Windows":
        local_app_data = os.getenv("LOCALAPPDATA", "")
        candidates = [
            r"C:\Program Files\Google\Chrome\Application\chrome.exe",
            r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
            str(Path(local_app_data) / "Google" / "Chrome" / "Application" / "chrome.exe") if local_app_data else "",
            r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
            r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
        ]
    else:
        # Linux / ChromeOS (Crostini) / macOS
        candidates = [
            "/usr/bin/google-chrome",
            "/usr/bin/google-chrome-stable",
            "/opt/google/chrome/google-chrome",
            "/usr/bin/chromium-browser",
            "/usr/bin/chromium",
            "/snap/bin/chromium",
            # macOS
            "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        ]

    for path in candidates:
        if path and Path(path).exists():
            return path
    return None


def _detect_proxy() -> str:
    """Return corporate proxy URL from environment if set, else empty string."""
    if config.HTTP_PROXY:
        return config.HTTP_PROXY
    for var in ("HTTPS_PROXY", "https_proxy", "HTTP_PROXY", "http_proxy"):
        val = os.getenv(var, "").strip()
        if val:
            return val
    return ""


def _is_cdp_ready(cdp_url: str) -> bool:
    try:
        with urllib.request.urlopen(f"{cdp_url}/json/version", timeout=1.0) as resp:
            return resp.status == 200
    except Exception:
        return False


def is_debug_browser_running() -> bool:
    """Return True if a local browser is already listening on the configured CDP port."""
    return _is_cdp_ready(f"http://127.0.0.1:{config.CDP_PORT}")


def launch_debug_browser_for_login(url: str | None = None) -> tuple[bool, str]:
    """Launch the user's local Chrome/Edge visibly in CDP debug mode for login/automation."""
    config.ensure_runtime_dirs()
    cdp_url = f"http://127.0.0.1:{config.CDP_PORT}"
    if _is_cdp_ready(cdp_url):
        return True, f"Debug browser is already running on port {config.CDP_PORT}."

    exe = find_local_browser_executable()
    if not exe:
        return False, (
            "No installed Google Chrome or Microsoft Edge found. "
            "Please install Chrome or Edge, or select the browser executable in Settings."
        )

    target_url = url or config.NAUKRI_LOGIN_URL
    cmd = [
        exe,
        f"--remote-debugging-port={config.CDP_PORT}",
        f"--user-data-dir={config.BROWSER_PROFILE_DIR}",
        "--no-first-run",
        "--no-default-browser-check",
        "--no-service-autorun",
        "--disable-background-networking",
        "--window-size=1366,768",
        target_url,
    ]
    proxy = _detect_proxy()
    if proxy:
        cmd.append(f"--proxy-server={proxy}")

    try:
        logger.info("Launching visible local debug browser: %s (port=%d)", exe, config.CDP_PORT)
        subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except Exception as exc:
        return False, f"Failed to launch browser: {exc}"

    if _wait_for_cdp(cdp_url, timeout_seconds=12.0):
        return True, f"Browser launched on debug port {config.CDP_PORT}. Please log in to Naukri if needed."
    return False, (
        f"Browser started, but debug port {config.CDP_PORT} did not respond in time. "
        "Close any other browser window using the assistant profile and try again."
    )


def _wait_for_cdp(cdp_url: str, timeout_seconds: float = 15.0) -> bool:
    deadline = time.time() + timeout_seconds
    while time.time() < deadline:
        if _is_cdp_ready(cdp_url):
            return True
        time.sleep(0.3)
    return False


def _apply_stealth(context: BrowserContext) -> None:
    """Apply playwright-stealth evasions (only used for Playwright fallback mode)."""
    stealth = Stealth(
        navigator_languages_override=("en-IN", "en"),
        navigator_platform_override="Win32",
    )
    stealth.apply_stealth_sync(context)


def _launch_playwright_persistent(
    playwright: Playwright,
    *,
    headless: bool = True,
    channel: str | None = None,
) -> BrowserContext:
    """Launch Playwright's persistent context (fallback if CDP mode fails)."""
    config.ensure_runtime_dirs()
    selected_channel = config.BROWSER_CHANNEL if channel is None else channel
    launch_args = [
        "--disable-blink-features=AutomationControlled",
        "--no-first-run",
        "--no-default-browser-check",
    ]
    common_kwargs: dict = {
        "user_data_dir": str(config.BROWSER_PROFILE_DIR),
        "headless": headless,
        "viewport": {"width": 1366, "height": 768},
        "locale": "en-IN",
        "timezone_id": "Asia/Kolkata",
        "args": launch_args,
        "ignore_default_args": ["--enable-automation"],
    }

    if selected_channel:
        try:
            logger.info("Playwright fallback: launching channel='%s' (headless=%s)", selected_channel, headless)
            context = playwright.chromium.launch_persistent_context(channel=selected_channel, **common_kwargs)
            _apply_stealth(context)
            return context
        except Exception as exc:
            logger.warning("Could not launch channel '%s' (%s); falling back to bundled Chromium.", selected_channel, exc)

    logger.info("Playwright fallback: bundled Chromium (headless=%s)", headless)
    context = playwright.chromium.launch_persistent_context(user_agent=config.USER_AGENT, **common_kwargs)
    _apply_stealth(context)
    return context


@contextmanager
def open_browser(headless: bool = True, channel: str | None = None) -> Iterator[tuple[BrowserContext, Page]]:
    """Open or attach to a persistent browser context.

    LOCAL_CDP mode (default):
      1. If Chrome/Edge is already running with --remote-debugging-port=<CDP_PORT>, attaches to it.
      2. Otherwise launches your real installed Chrome/Edge as a plain OS process
         (zero Playwright launch flags, zero stealth JS injection) and connects over CDP.
         This avoids the bot-detection issues that Playwright-managed Chromium triggers on login pages.

    PLAYWRIGHT mode (fallback):
      Uses Playwright's launch_persistent_context with stealth overrides.
    """
    config.ensure_runtime_dirs()
    cdp_url = f"http://127.0.0.1:{config.CDP_PORT}"

    with sync_playwright() as pw:
        if config.BROWSER_MODE == "local_cdp":
            already_running = _is_cdp_ready(cdp_url)
            proc: subprocess.Popen | None = None

            if already_running:
                logger.info("Attaching to already-running local browser at %s", cdp_url)
            else:
                exe = find_local_browser_executable()
                if not exe:
                    raise RuntimeError(
                        "No installed Google Chrome or Microsoft Edge found on this machine. "
                        "Please install Google Chrome or Microsoft Edge to run Naukri Auto-Apply."
                    )
                else:
                    cmd = [
                        exe,
                        f"--remote-debugging-port={config.CDP_PORT}",
                        # Use a dedicated isolated profile so this instance can start
                        # independently even when the user's personal Chrome is open.
                        f"--user-data-dir={config.BROWSER_PROFILE_DIR}",
                        "--no-first-run",
                        "--no-default-browser-check",
                        "--no-service-autorun",
                        "--disable-background-networking",
                        "--window-size=1366,768",
                        # Always pass a real browser User-Agent so Akamai/Cloudflare
                        # don't block headless or non-standard UA strings.
                        f"--user-agent={config.USER_AGENT}",
                    ]
                    if headless:
                        cmd.append("--headless=new")

                    # Corporate proxy support: pass --proxy-server if detected
                    proxy = _detect_proxy()
                    if proxy:
                        cmd.append(f"--proxy-server={proxy}")
                        logger.info("Using corporate proxy: %s", proxy)

                    logger.info("Launching local browser: %s (headless=%s)", exe, headless)
                    proc = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

                    if not _wait_for_cdp(cdp_url, timeout_seconds=15.0):
                        proc.terminate()
                        raise RuntimeError(
                            f"Local browser did not expose CDP on {cdp_url} within 15s. "
                            "Make sure all other Chrome windows using this profile are closed first."
                        )

            if already_running or proc is not None:
                browser = pw.chromium.connect_over_cdp(cdp_url)
                try:
                    context = browser.contexts[0] if browser.contexts else browser.new_context()
                    page = (context.pages[0] if context.pages else context.new_page())
                    page.set_default_timeout(20_000)
                    yield context, page
                finally:
                    try:
                        export_session_snapshot(context)
                    except Exception:
                        pass
                    try:
                        cdp_session = browser.new_browser_cdp_session()
                        cdp_session.send("Browser.close")
                    except Exception:
                        pass
                    try:
                        browser.close()
                    except Exception:
                        pass
                    if proc is not None and proc.poll() is None:
                        proc.terminate()
                        try:
                            proc.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            proc.kill()
                return

        # Fallback: Playwright-managed persistent context
        context = _launch_playwright_persistent(pw, headless=headless, channel=channel)
        try:
            page = context.pages[0] if context.pages else context.new_page()
            page.set_default_timeout(20_000)
            yield context, page
        finally:
            try:
                export_session_snapshot(context)
            except Exception:
                pass
            context.close()


def export_session_snapshot(context: BrowserContext) -> None:
    """Save an optional Playwright storageState JSON snapshot for diagnostics/backup."""
    config.ensure_runtime_dirs()
    context.storage_state(path=str(config.SESSION_FILE))


def has_saved_profile() -> bool:
    """Return True when the persistent browser profile directory has stored state."""
    if not config.BROWSER_PROFILE_DIR.exists():
        return False
    return any(config.BROWSER_PROFILE_DIR.iterdir())


def is_login_page_url(url: str) -> bool:
    """Return True if the URL indicates Naukri's login wall."""
    lowered = (url or "").lower()
    return "/nlogin" in lowered or "login" in lowered.split("?")[0].rstrip("/").split("/")[-1:]


def verify_session(page: Page) -> bool:
    """Navigate to Naukri's authenticated profile page and confirm login is active."""
    logger.info("Verifying Naukri session at %s", config.NAUKRI_PROFILE_URL)
    page.goto(config.NAUKRI_PROFILE_URL, wait_until="domcontentloaded")
    try:
        page.wait_for_load_state("networkidle", timeout=10_000)
    except Exception:
        pass

    current_url = page.url.lower()
    if "/nlogin" in current_url:
        logger.warning("Redirected to login page: %s", page.url)
        return False

    if "/mnjuser/" in current_url:
        logger.info("Session verified on %s", page.url)
        return True

    login_btn = page.locator("a#login_Layer, button:has-text('Login'), form[name='login-form']").first
    try:
        if login_btn.is_visible(timeout=2_000):
            logger.warning("Login button visible on %s; session not active.", page.url)
            return False
    except Exception:
        pass

    return "/nlogin" not in current_url
