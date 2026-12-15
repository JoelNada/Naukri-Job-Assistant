"""Knows this app's version and looks for newer releases on GitHub. Sends nothing about the user."""

from __future__ import annotations

import logging
import platform
import re
import sys
import threading
import time
from pathlib import Path
from typing import Any

import requests

logger = logging.getLogger(__name__)

REPOSITORY = "JoelNada/Naukri-Job-Assistant"
LATEST_RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES_URL = f"https://github.com/{REPOSITORY}/releases/"


def installer_name() -> str:
    """Return the release file that installs this app on this computer."""
    if sys.platform == "win32":
        return "NaukriJobAssistant_Setup.exe"
    arch = "arm64" if platform.machine().lower() in ("aarch64", "arm64") else "amd64"
    return f"naukri-job-assistant_{arch}.deb"


CHECK_EVERY_SECONDS = 6 * 60 * 60

# Releases before this one did not record which version the user had.
FIRST_VERSION = (1, 0, 0)
APP_VERSION = (Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent)) / "VERSION").read_text(encoding="utf-8").strip()


def parse_version(text: Any) -> tuple[int, int, int] | None:
    """Read "2.1.0" or "v2.1.0". Anything else, such as a beta, is not a version to offer."""
    found = re.fullmatch(r"v?(\d{1,5})\.(\d{1,5})\.(\d{1,5})", str(text or "").strip())
    return (int(found[1]), int(found[2]), int(found[3])) if found else None


def _current() -> tuple[int, int, int]:
    version = parse_version(APP_VERSION)
    if version is None:
        raise ValueError(f"The VERSION file must look like 2.1.0, not {APP_VERSION!r}")
    return version


def upgraded_from(seen: Any, has_earlier_data: bool) -> str | None:
    """Return the version the user had before this one, or None for a new user or no change."""
    if not seen and not has_earlier_data:
        return None
    previous = parse_version(seen) or FIRST_VERSION
    return ".".join(map(str, previous)) if previous < _current() else None


def _plain_notes(body: Any) -> list[str]:
    """Return the first few lines of the release notes without Markdown marks."""
    lines = (re.sub(r"^[\s#>*+-]+|[*`]|\[([^\]]*)\]\([^)]*\)", r"\1", line).strip() for line in str(body or "").splitlines())
    return [line[:160] for line in lines if line][:5]


class UpdateChecker:
    def __init__(self) -> None:
        self.available: dict[str, Any] | None = None  # version, notes, url

    def check(self) -> dict[str, Any] | None:
        """Ask GitHub for the newest release and remember it if it is newer than this app."""
        try:
            reply = requests.get(
                LATEST_RELEASE_API,
                headers={"Accept": "application/vnd.github+json", "User-Agent": "NaukriJobAssistant"},
                timeout=10,
            )
            if reply.status_code == 404:  # nothing has been released yet
                self.available = None
                return None
            reply.raise_for_status()
            release = reply.json()
            version = parse_version(release["tag_name"])
        except (requests.RequestException, ValueError, KeyError, TypeError) as exc:
            logger.info("Update check failed: %s", exc)
            raise RuntimeError("Could not check for updates. Check your internet connection and try again.") from exc

        if version is None or version <= _current():
            self.available = None
            return None
        self.available = {
            "version": ".".join(map(str, version)),
            "notes": _plain_notes(release.get("body")),
            "url": self._download_url(release),
        }
        return self.available

    @staticmethod
    def _download_url(release: dict[str, Any]) -> str:
        """Prefer the installer itself. Only ever return an address inside this project's releases."""
        for asset in release.get("assets") or []:
            url = str(asset.get("browser_download_url") or "")
            if asset.get("name") == installer_name() and url.startswith(RELEASES_URL + "download/"):
                return url
        return RELEASES_URL + "latest"

    def start(self) -> None:
        """Check now and every few hours, quietly, for as long as the app is open."""

        def loop() -> None:
            while True:
                try:
                    self.check()
                except RuntimeError:
                    pass  # already logged; the next check may work
                time.sleep(CHECK_EVERY_SECONDS)

        threading.Thread(target=loop, daemon=True).start()
