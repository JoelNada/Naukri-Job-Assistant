"""Desktop app: a native window showing the interface in ui/, and the bridge it calls."""

from __future__ import annotations

import logging
import os
import sys
import threading
import webbrowser
from collections import deque
from datetime import datetime, timedelta
from functools import wraps
from pathlib import Path
from typing import Any, Callable

import webview

if sys.platform.startswith("linux"):
    # Avoid QtWebEngine GPU/Wayland compositor flickering on Linux (e.g. Crostini).
    os.environ.setdefault("PYWEBVIEW_GUI", "qt")
    os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--disable-gpu --disable-gpu-compositing")
    if os.environ.get("DISPLAY"):
        os.environ.setdefault("QT_QPA_PLATFORM", "xcb")

import config
from core.ai import has_any_ai
from core.browser import browser_name, is_profile_in_use
from core.insights import build_insights, job_view
from core.job_export import export_jobs_csv
from core import gmail
from core.notifier import create_file_handler, send_daily_summary, send_welcome
from core.interview_prep import generate_interview_prep
from core.portals.registry import get_portal, is_implemented_portal, portal_display_name
from core.questionnaire import (
    AiLimitError,
    build_candidate_context,
    extract_profile_and_keywords_from_resume,
    extract_resume_text,
    save_user_answer,
)
from core.runner import AutomationRunner
from core.schedule import FLAG, set_daily_run
from core.secret_store import STORE_NAME
from core.settings_form import SettingsError, merge_settings, settings_view
from core.tracker import JobTracker
from core.updates import APP_VERSION, UpdateChecker, upgraded_from

logger = logging.getLogger(__name__)

APP_TITLE = "Naukri Job Assistant"


def _resource_path(relative: str) -> Path:
    """Resolve bundled files both from source and inside the packaged app."""
    return Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / relative


class MemoryLogHandler(logging.Handler):
    """Keeps recent log lines for the Automation page."""

    def __init__(self) -> None:
        super().__init__()
        self.lines: deque[str] = deque(maxlen=2000)
        self.setFormatter(logging.Formatter("%(asctime)s  %(levelname)-7s %(message)s", "%H:%M:%S"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.lines.append(self.format(record))
        except Exception:
            self.handleError(record)


def _bridge(method: Callable[..., Any]) -> Callable[..., dict[str, Any]]:
    """Return {"ok": True, "data": ...} or {"ok": False, "error": ...}; never raise into the page."""

    @wraps(method)
    def wrapper(self: "Api", *args: Any) -> dict[str, Any]:
        try:
            return {"ok": True, "data": method(self, *args)}
        except SettingsError as exc:
            return {"ok": False, "error": str(exc), "fields": exc.fields}
        except (ValueError, RuntimeError) as exc:
            return {"ok": False, "error": str(exc)}
        except Exception as exc:
            logger.exception("Interface call %s failed: %s", method.__name__, exc)
            return {"ok": False, "error": f"That did not work: {exc}"}

    return wrapper


class Api:
    """Every public method can be called by the interface. Keep attributes private."""

    def __init__(self, log_handler: MemoryLogHandler) -> None:
        has_earlier_data = config.USER_CONFIG_FILE.exists() or config.APPLIED_JOBS_FILE.exists()
        self._cfg = config.load_user_config()
        self._settings_damaged = config.SETTINGS_LOAD_FAILED
        # With unreadable settings, do nothing here that would save defaults over the user's file.
        self._upgraded_from = None if self._settings_damaged else upgraded_from(self._cfg.get("last_seen_version"), has_earlier_data)
        if not self._upgraded_from and not self._settings_damaged and self._cfg.get("last_seen_version") != APP_VERSION:
            # Saved now, or a new user's next start would look like an upgrade.
            self._cfg["last_seen_version"] = APP_VERSION
            try:
                config.save_user_config(self._cfg)
            except OSError as exc:
                logger.warning("Could not save the version: %s", exc)
        self._updates = UpdateChecker()
        self._tracker = JobTracker()
        if not is_profile_in_use() and self._tracker.recover_interrupted():
            logger.warning("The last run was cut short. What it had done was kept.")
        self._runner = AutomationRunner(self._tracker)
        self._log = log_handler
        self._window: Any = None
        self._settings_lock = threading.Lock()
        self._prep_lock = threading.Lock()
        self._preparing: set[str] = set()  # jobs whose interview preparation is being made

    # ── Reading ───────────────────────────────────────────────────────────────
    @_bridge
    def get_status(self) -> dict[str, Any]:
        """Small and cheap: the page asks for this every second."""
        runner = self._runner
        portals = [pid for pid in config.ENABLED_PORTALS if is_implemented_portal(pid)] or ["naukri"]
        portal_quotas: dict[str, dict[str, int]] = {}
        total_used = 0
        total_cap = 0
        for pid in portals:
            cap_info = get_portal(pid).capabilities
            limits = config.get_portal_limits(
                pid,
                default_cap=cap_info.default_daily_cap,
                default_delay=cap_info.default_delay_range,
                supports_refresh=cap_info.supports_profile_refresh,
            )
            used = self._tracker.get_today_cap_usage(platform=pid)
            cap = int(limits["daily_cap"])
            portal_quotas[pid] = {"used": used, "cap": cap}
            total_used += used
            total_cap += cap
        return {
            "state": runner.state,
            "dryRun": runner.dry_run,
            "message": runner.message,
            "activity": list(runner.activity)[-50:],
            "quota": {"used": total_used, "cap": total_cap},
            "portalQuotas": portal_quotas,
            "setup": self._setup(),
            "update": self._updates.available,
            "updateProgress": self._updates.get_progress(),
            "revision": self._tracker.revision,
            "preparing": sorted(self._preparing),
        }

    @_bridge
    def get_data(self) -> dict[str, Any]:
        """Everything built from job history. The page asks again only when `revision` changes."""
        revision = self._tracker.revision
        records = self._tracker.get_jobs_by_day("all", status=None)
        return {
            "revision": revision,
            "jobs": [job_view(r) for r in records],
            "runs": self._tracker.get_runs(),
            "insights": build_insights(records),
            "notices": self._notices(records),
        }

    @_bridge
    def get_settings(self) -> dict[str, Any]:
        return settings_view(self._cfg)

    @_bridge
    def get_log(self) -> list[str]:
        return list(self._log.lines)

    def _setup(self) -> dict[str, Any]:
        resume = str(self._cfg.get("resume_path") or "")
        return {
            "session": self._tracker.get_session(),
            "sessions": self._tracker.get_sessions(),
            "browser": browser_name(),
            "gemini": has_any_ai(),
            "refresh": self._tracker.get_refresh(),
            "refreshes": self._tracker.get_refreshes(),
            "resume": Path(resume).name if resume and Path(resume).is_file() else None,
        }

    def _notices(self, records: list[dict[str, Any]]) -> list[dict[str, str]]:
        notices = []
        if self._settings_damaged:
            notices.append({"page": "settings", "text": "Your settings file was damaged, so safe defaults were loaded. Check them before the next run."})
        refreshes = self._tracker.get_refreshes()
        if not refreshes and self._tracker.get_refresh():
            refreshes = {"naukri": self._tracker.get_refresh()}
        for pid, refresh in refreshes.items():
            if refresh and not refresh.get("ok") and refresh.get("at"):
                try:
                    when = datetime.fromisoformat(str(refresh["at"]))
                except ValueError:
                    continue
                name = portal_display_name(pid)
                notices.append({"page": "automation", "text": f"Your {name} profile could not be refreshed on {when:%d %b}. You can update your headline on {name} yourself."})
        unconfirmed = sum(r.get("status") == "unconfirmed" and not r.get("stage") for r in records)
        if unconfirmed:
            notices.append({"page": "applications", "text": f"{unconfirmed} application{'s' * (unconfirmed > 1)} not confirmed by the portal. Check and update the stage."})
        limited = sum(r.get("status") == "ai_limit" and not r.get("stage") and not r.get("dismissed") for r in records)
        if limited:
            notices.append({"page": "discover", "text": f"{limited} job{'s' * (limited > 1)} left for you: your Gemini API limit was reached. Apply from Action required."})
        unanswered = sum(r.get("status") == "skipped_unknown_question" and not r.get("stage") and not r.get("dismissed") for r in records)
        if unanswered:
            notices.append({"page": "discover", "text": f"{unanswered} job{'s' * (unanswered > 1)} skipped on an unknown question. Answer and save it in Action required."})
        blocked = sum(r.get("status") == "blocked" and not r.get("stage") and not r.get("dismissed") for r in records)
        if blocked:
            notices.append({"page": "discover", "text": f"{blocked} job{'s' * (blocked > 1)} needed verification on the portal. Open from Action required."})
        now = datetime.now()
        for r in records:
            if r.get("stage") == "interview" and r.get("interview_at"):
                try:
                    when = datetime.fromisoformat(str(r["interview_at"]))
                except ValueError:
                    continue
                if now <= when <= now + timedelta(days=2):
                    notices.append({"page": "interviews", "text": f"Interview with {r['company']} on {when:%d %b at %H:%M}."})
        return notices

    # ── Version ───────────────────────────────────────────────────────────────
    @_bridge
    def get_app_info(self) -> dict[str, Any]:
        return {"version": APP_VERSION, "upgradedFrom": self._upgraded_from, "windows": sys.platform == "win32", "secretStore": STORE_NAME}

    @_bridge
    def mark_version_seen(self) -> None:
        self._upgraded_from = None
        with self._settings_lock:
            self._cfg = {**self._cfg, "last_seen_version": APP_VERSION}
            config.save_user_config(self._cfg)

    @_bridge
    def check_for_updates(self) -> str:
        found = self._updates.check()
        return f"Version {found['version']} is available" if found else f"You have the latest version, {APP_VERSION}"

    @_bridge
    def open_update(self) -> None:
        if not self._updates.available:
            raise ValueError("You already have the latest version.")
        webbrowser.open(self._updates.available["url"])

    @_bridge
    def install_update(self) -> str:
        def close_window() -> None:
            try:
                self._window.destroy()
            except Exception:
                pass

        outcome = self._updates.start_install(on_windows_launch=close_window)
        if outcome == "fallback_browser" and self._updates.available:
            webbrowser.open(self._updates.available["url"])
        return outcome

    # ── Automation ────────────────────────────────────────────────────────────
    @_bridge
    def start_run(self, dry_run: bool, portals: list[str] | None = None) -> None:
        # Anything but an explicit False is a dry run.
        self._runner.start(dry_run is not False, portals=portals)

    @_bridge
    def stop_run(self) -> None:
        self._runner.stop()

    @_bridge
    def open_login(self, portal_id: str = "naukri") -> None:
        try:
            self._runner.open_login(portal_id or "naukri")
        except KeyError as exc:
            raise ValueError(str(exc)) from exc

    @_bridge
    def check_login(self, portal_id: str = "naukri") -> None:
        try:
            self._runner.check_login(portal_id or "naukri")
        except KeyError as exc:
            raise ValueError(str(exc)) from exc

    # ── Jobs ──────────────────────────────────────────────────────────────────
    @_bridge
    def set_stage(self, job_id: str, stage: str, interview_at: str | None = None) -> None:
        self._tracker.set_stage(job_id, stage, interview_at)
        prep = (self._tracker.get_job(job_id) or {}).get("prep")
        # Reaching the interview stage starts preparation on its own, once, when an AI key is saved.
        if stage == "interview" and has_any_ai() and (not prep or prep.get("error")):
            self._start_prep(job_id)

    @_bridge
    def dismiss_job(self, job_id: str) -> None:
        self._tracker.set_dismissed(job_id, True)

    @_bridge
    def save_question_answer(self, question: str, answer: str, job_id: str = "") -> None:
        save_user_answer(question, answer)
        if job_id:
            try:
                self._tracker.set_dismissed(job_id, True)
            except ValueError:
                pass

    @_bridge
    def prepare_interview(self, job_id: str) -> None:
        if not self._tracker.get_job(job_id):
            raise ValueError("That job is no longer in your history.")
        if not has_any_ai():
            raise ValueError("Add and save your Gemini API key (or a backup AI provider) under Settings first.")
        self._start_prep(job_id)

    def _start_prep(self, job_id: str) -> None:
        with self._prep_lock:
            if job_id in self._preparing:
                return
            self._preparing.add(job_id)
        threading.Thread(target=self._make_prep, args=(job_id,), daemon=True).start()

    def _make_prep(self, job_id: str) -> None:
        try:
            job = self._tracker.get_job(job_id) or {}
            context = build_candidate_context(extract_resume_text(config.RESUME_PATH))
            try:
                prep = generate_interview_prep(job, context, config.GEMINI_API_KEY, config.GEMINI_MODEL)
            except AiLimitError:
                prep = {"error": "Your Gemini API limit was reached. Try again later."}
            except Exception as exc:
                logger.warning("Interview preparation failed for %s: %s", job.get("company"), exc)
                prep = {"error": "The preparation could not be made. Try again."}
            self._tracker.set_prep(job_id, prep)
        except Exception as exc:
            logger.exception("Could not save interview preparation: %s", exc)
        finally:
            with self._prep_lock:
                self._preparing.discard(job_id)

    @_bridge
    def add_application(self, job: dict[str, str]) -> str:
        fields = {key: str(job.get(key) or "") for key in ("title", "company", "url", "day")}
        return self._tracker.add_application(
            **fields,
            stage=str(job.get("stage") or "applied"),
            platform=str(job.get("platform") or "manual"),
        )

    @_bridge
    def remove_application(self, job_id: str) -> None:
        self._tracker.remove_application(job_id)

    @_bridge
    def open_job(self, job_id: str) -> None:
        # The page sends an id, not an address, so it cannot be used to open anything else.
        url = str((self._tracker.get_job(job_id) or {}).get("url") or "")
        if not url.startswith(("https://", "http://")):
            raise ValueError("This job has no link.")
        webbrowser.open(url)

    @_bridge
    def export_csv(self, job_ids: list[str]) -> str | None:
        wanted = set(job_ids)
        jobs = [r for r in self._tracker.get_jobs_by_day("all", status=None) if r["job_id"] in wanted]
        if not jobs:
            raise ValueError("There are no jobs in this list to export.")
        chosen = self._window.create_file_dialog(
            webview.FileDialog.SAVE, save_filename=f"job_assistant_jobs_{self._tracker.today_key()}.csv", file_types=("CSV file (*.csv)",)
        )
        if not chosen:
            return None
        path = chosen if isinstance(chosen, str) else chosen[0]
        try:
            export_jobs_csv(jobs, path)
        except OSError as exc:
            raise ValueError("Could not save the file. If it is open in Excel, close it and try again.") from exc
        return f"Exported {len(jobs)} job{'s' * (len(jobs) > 1)} to {Path(path).name}"

    # ── Settings ──────────────────────────────────────────────────────────────
    @_bridge
    def save_settings(self, changes: dict[str, Any]) -> dict[str, Any]:
        return self._save(changes)

    def _save(self, changes: dict[str, Any]) -> dict[str, Any]:
        with self._settings_lock:
            merged = merge_settings(self._cfg, changes)
            before, after = ((cfg.get("schedule_enabled"), cfg.get("schedule_time")) for cfg in (self._cfg, merged))
            if before != after and (before[0] or after[0]):
                # First, so a schedule the computer refuses is not shown as switched on.
                set_daily_run(merged["schedule_time"] if merged["schedule_enabled"] else None)
            self._cfg = merged
            stored = config.save_user_config(self._cfg)
            self._settings_damaged = False
        if not stored:
            raise RuntimeError(f"Saved, but {STORE_NAME} did not accept your key or password. It works until you close the app.")
        return settings_view(merged)

    @_bridge
    def choose_resume(self) -> dict[str, Any] | None:
        chosen = self._window.create_file_dialog(webview.FileDialog.OPEN, file_types=("Resume (*.pdf;*.docx;*.txt)",))
        return self._save({"resume_path": chosen[0]}) if chosen else None

    @_bridge
    def autofill_from_resume(self) -> dict[str, Any]:
        resume = str(self._cfg.get("resume_path") or "")
        if not resume or not Path(resume).is_file():
            raise ValueError("Choose your resume first.")
        if not has_any_ai():
            raise ValueError("Add and save your Gemini API key (or a backup AI provider) first.")
        found = extract_profile_and_keywords_from_resume(Path(resume), config.GEMINI_API_KEY, config.GEMINI_MODEL)
        profile_keys = (
            "full_name",
            "current_company",
            "current_title",
            "total_experience",
            "current_location",
            "work_authorization",
            "linkedin_url",
            "github_url",
            "skills",
        )
        changes: dict[str, Any] = {
            "candidate_profile": {key: found[key] for key in profile_keys if str(found.get(key) or "").strip()}
        }
        if isinstance(found.get("search_queries"), list) and any(str(q).strip() for q in found["search_queries"]):
            changes["search_queries"] = found["search_queries"]
        if isinstance(found.get("experience_years"), int) and 0 <= found["experience_years"] <= 50:
            changes["experience_years"] = found["experience_years"]
        return self._save(changes)

    def _store(self, values: dict[str, Any]) -> dict[str, Any]:
        """Save values the app sets itself (not typed on a form), such as the connected Gmail address."""
        with self._settings_lock:
            self._cfg = {**self._cfg, **values}
            config.save_user_config(self._cfg)
        return settings_view(self._cfg)

    @_bridge
    def connect_gmail(self) -> dict[str, Any]:
        """Opens Google sign-in in the browser and waits (up to 3 minutes) for the user to finish."""
        address, name = gmail.connect()
        view = self._store({"gmail_address": address, "gmail_name": name})
        # One welcome email per Gmail account, sent the first time it is connected on this computer.
        welcomed = list(self._cfg.get("welcome_sent_to") or [])
        if address.lower() not in welcomed:
            try:
                send_welcome(address, name or str(self._cfg.get("candidate_profile", {}).get("full_name") or "").split(" ")[0])
                view = self._store({"welcome_sent_to": [*welcomed, address.lower()]})
            except gmail.GmailError as exc:
                logger.warning("Welcome email failed: %s", exc)
        return view

    @_bridge
    def disconnect_gmail(self) -> dict[str, Any]:
        gmail.disconnect()
        # Disconnecting on purpose should not bring the sign-in screen back.
        return self._store({"gmail_address": "", "gmail_name": "", "sign_in_skipped": True})

    @_bridge
    def send_test_email(self) -> str:
        if not gmail.is_connected():
            raise ValueError("Connect Gmail first.")
        jobs = [j for j in self._tracker.get_jobs_by_day(status=None) if not j.get("manual") and j.get("status") != "dry_run"]
        try:
            to = send_daily_summary(jobs, test=True)
        except gmail.GmailDisconnected:
            self._store({"gmail_address": "", "gmail_name": ""})
            raise
        return f"Sent today's summary to {to}"


def setup_logging() -> MemoryLogHandler:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    memory = MemoryLogHandler()
    root.addHandler(memory)
    try:
        root.addHandler(create_file_handler())
    except OSError as exc:
        logger.warning("Could not create a log file: %s", exc)
    return memory


def _fits_screen(width: int, height: int) -> bool:
    """Return True if a window of this size leaves the taskbar visible on the main screen."""
    screens = webview.screens
    return not screens or (screens[0].width >= width and screens[0].height >= height + 48)


def _repair_schedule(cfg: dict[str, Any]) -> None:
    """Set the daily run again at each start: reinstalling or moving the app leaves the old one pointing nowhere."""
    if not (cfg.get("schedule_enabled") and getattr(sys, "frozen", False)) or os.getenv("NAUKRI_DATA_DIR"):
        return
    try:
        set_daily_run(cfg["schedule_time"])
    except (OSError, ValueError, RuntimeError) as exc:
        logger.warning("The daily run could not be set again: %s", exc)


def main() -> None:
    if FLAG in sys.argv[1:]:
        from core.background import run_scheduled

        sys.exit(run_scheduled())
    page = _resource_path("ui/dist/index.html")
    if not page.exists():
        sys.exit("The interface has not been built. Run: cd ui, then npm ci, then npm run build")
    api = Api(setup_logging())
    api._updates.start()
    threading.Thread(target=_repair_schedule, args=(api._cfg,), daemon=True).start()
    api._window = webview.create_window(
        APP_TITLE,
        url=page.as_uri(),
        js_api=api,
        width=1440,
        height=940,
        min_size=(480, 480),
        maximized=not _fits_screen(1440, 940),
        zoomable=True,  # Ctrl and + or - make everything larger or smaller
        background_color="#EDF1EF",
    )
    icon = "assets/app_icon.ico" if sys.platform == "win32" else "assets/app_icon.png"
    webview.start(icon=str(_resource_path(icon)), debug=os.getenv("NAUKRI_UI_DEBUG") == "1")


if __name__ == "__main__":
    main()
