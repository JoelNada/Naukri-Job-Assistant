"""Knows this app's version and looks for newer releases on GitHub. Sends nothing about the user."""

from __future__ import annotations

import hashlib
import hmac
import logging
import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any, Callable

import requests

logger = logging.getLogger(__name__)

REPOSITORY = "JoelNada/Naukri-Job-Assistant"
LATEST_RELEASE_API = f"https://api.github.com/repos/{REPOSITORY}/releases/latest"
RELEASES_URL = f"https://github.com/{REPOSITORY}/releases/"
CHECKSUMS_NAME = "SHA256SUMS.txt"
MAX_INSTALLER_BYTES = 500 * 1024 * 1024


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


def parse_checksum(sums_text: str, asset_name: str) -> str | None:
    """Extract the expected lowercase SHA-256 hex digest for `asset_name` from a sha256sum file."""
    wanted = asset_name.strip()
    for raw_line in (sums_text or "").splitlines():
        line = raw_line.strip()
        if not line:
            continue
        match = re.fullmatch(r"([0-9a-fA-F]{64})\s+\*?(.+)", line)
        if not match:
            continue
        name = Path(match.group(2).strip()).name
        if name == wanted:
            return match.group(1).lower()
    return None


def verify_file_sha256(path: Path, expected_hex: str) -> bool:
    """Return True iff `path`'s SHA-256 digest matches `expected_hex`."""
    expected = (expected_hex or "").strip().lower()
    if not re.fullmatch(r"[0-9a-f]{64}", expected):
        return False
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while True:
            chunk = fh.read(65536)
            if not chunk:
                break
            digest.update(chunk)
    return hmac.compare_digest(digest.hexdigest().lower(), expected)


class UpdateChecker:
    def __init__(self) -> None:
        self.available: dict[str, Any] | None = None  # version, notes, url, checksum_url, canInstall
        self.progress: dict[str, Any] = {"state": "idle", "percent": 0, "message": ""}
        self._lock = threading.Lock()
        self._installing = False

    def _set_progress(self, state: str, percent: int = 0, message: str = "") -> None:
        with self._lock:
            self.progress = {"state": state, "percent": max(0, min(100, int(percent))), "message": message}

    def get_progress(self) -> dict[str, Any]:
        with self._lock:
            return dict(self.progress)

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
        url = self._download_url(release)
        checksum_url = self._asset_url(release, CHECKSUMS_NAME)
        can_install = bool(checksum_url and url.startswith(RELEASES_URL + "download/"))
        self.available = {
            "version": ".".join(map(str, version)),
            "notes": _plain_notes(release.get("body")),
            "url": url,
            "checksum_url": checksum_url,
            "canInstall": can_install,
        }
        return self.available

    @staticmethod
    def _asset_url(release: dict[str, Any], filename: str) -> str | None:
        """Return an asset download URL only if it lives under this project's GitHub Releases."""
        for asset in release.get("assets") or []:
            url = str(asset.get("browser_download_url") or "")
            if asset.get("name") == filename and url.startswith(RELEASES_URL + "download/"):
                return url
        return None

    @classmethod
    def _download_url(cls, release: dict[str, Any]) -> str:
        """Prefer the installer itself. Only ever return an address inside this project's releases."""
        return cls._asset_url(release, installer_name()) or (RELEASES_URL + "latest")

    def start_install(self, on_windows_launch: Callable[[], None] = lambda: None) -> str:
        """Download, SHA-256 verify, and launch the OS installer in a background thread."""
        update = self.available
        if not update:
            raise ValueError("You already have the latest version.")
        url = str(update.get("url") or "")
        checksum_url = str(update.get("checksum_url") or "")
        if not checksum_url or not url.startswith(RELEASES_URL + "download/"):
            return "fallback_browser"

        with self._lock:
            if self._installing:
                return "busy"
            self._installing = True
            self.progress = {"state": "downloading", "percent": 0, "message": "Downloading update..."}

        threading.Thread(
            target=self._download_and_install,
            args=(url, checksum_url, installer_name(), on_windows_launch),
            daemon=True,
        ).start()
        return "started"

    def _download_and_install(
        self,
        url: str,
        checksum_url: str,
        filename: str,
        on_windows_launch: Callable[[], None],
    ) -> None:
        target_dir = Path(tempfile.gettempdir()) / "naukri-job-assistant-updates"
        part_path = target_dir / f"{filename}.part"
        target_path = target_dir / filename
        headers = {"User-Agent": "NaukriJobAssistant"}
        try:
            target_dir.mkdir(parents=True, exist_ok=True)
            sums_reply = requests.get(checksum_url, headers=headers, timeout=15)
            sums_reply.raise_for_status()
            expected = parse_checksum(sums_reply.text, filename)
            if not expected:
                raise RuntimeError(f"Checksum entry for {filename} was missing.")

            with requests.get(url, headers=headers, stream=True, timeout=(10, 120)) as reply:
                reply.raise_for_status()
                total = int(reply.headers.get("Content-Length") or 0)
                if total > MAX_INSTALLER_BYTES:
                    raise RuntimeError("Installer file is unexpectedly large.")
                downloaded = 0
                with part_path.open("wb") as fh:
                    for chunk in reply.iter_content(chunk_size=65536):
                        if not chunk:
                            continue
                        downloaded += len(chunk)
                        if downloaded > MAX_INSTALLER_BYTES:
                            raise RuntimeError("Installer file exceeded safety limit.")
                        fh.write(chunk)
                        if total > 0:
                            pct = min(99, int(downloaded * 100 / total))
                            self._set_progress("downloading", pct, f"Downloading update... {pct}%")

            self._set_progress("verifying", 100, "Verifying download integrity...")
            if not verify_file_sha256(part_path, expected):
                part_path.unlink(missing_ok=True)
                raise RuntimeError("Download checksum did not match. Please try again.")

            os.replace(part_path, target_path)
            if sys.platform == "win32":
                self._set_progress("installing", 100, "Installing update and restarting...")
                subprocess.Popen(
                    [str(target_path), "/SILENT", "/SP-", "/CLOSEAPPLICATIONS", "/relaunch=1"],
                    close_fds=True,
                )
                time.sleep(0.6)
                on_windows_launch()
            elif shutil.which("pkexec") and shutil.which("apt"):
                self._set_progress("installing", 100, "Enter your password in the system prompt to install.")
                subprocess.Popen(["pkexec", "apt", "install", "-y", str(target_path)], close_fds=True)
            else:
                cmd = f"sudo apt install -y {shlex.quote(str(target_path))}"
                self._set_progress("ready", 100, f"Downloaded. Install with: {cmd}")
        except Exception as exc:
            part_path.unlink(missing_ok=True)
            logger.warning("In-app update failed: %s", exc)
            self._set_progress("error", 0, f"Update failed: {str(exc)[:180]}")
        finally:
            with self._lock:
                self._installing = False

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
