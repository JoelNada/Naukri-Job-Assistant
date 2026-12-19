"""Persistent JSON tracker for applied/skipped jobs and daily execution caps."""

from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from datetime import date, datetime, timedelta
from functools import wraps
from pathlib import Path
from typing import Any, Callable

import config
from core.file_access import only_one_process, retry_if_busy
from core.portals.base import DEFAULT_PORTAL_ID, make_dedupe_key, make_job_id
from core.portals.registry import portal_display_name

logger = logging.getLogger(__name__)

# Statuses that use up the daily cap. "unconfirmed" counts because it may have been submitted.
CAP_STATUSES = {"applied", "unconfirmed"}

TERMINAL_SKIP_STATUSES = {
    "applied",
    "skipped_external",
    "already_applied_on_site",
}

CROSS_PORTAL_DEDUPE_STATUSES = {"applied", "unconfirmed", "already_applied_on_site"}
CROSS_PORTAL_DEDUPE_STAGES = {"applied", "under_review", "interview", "offer"}


# Where an application stands. The app sets "applied"; the user moves jobs through the rest.
STAGES = ("saved", "applied", "under_review", "interview", "offer", "rejected")
APPLIED_STATUSES = {"applied", "already_applied_on_site"}
USER_FIELDS = ("stage", "stages", "interview_at", "manual", "prep", "dismissed")
MAX_DESCRIPTION = 4000
MAX_RUN_HISTORY = 200
SCORES_KEPT_DAYS = 60


def record_platform(record: dict) -> str:
    """Return the normalized portal ID for a job record (defaulting legacy records cleanly)."""
    platform = str(record.get("platform") or "").strip().lower()
    if platform:
        return platform
    return "manual" if record.get("manual") else DEFAULT_PORTAL_ID


def effective_stage(record: dict) -> str | None:
    """Return the stage the user chose, or "applied" for jobs the app applied to."""
    return record.get("stage") or ("applied" if record.get("status") in APPLIED_STATUSES else None)


def applied_on(record: dict) -> str | None:
    """Return when the application was sent, or None if it was not sent or the date is unknown."""
    if record.get("status") == "applied":
        return record.get("timestamp")
    return (record.get("stages") or {}).get("applied")


def _synced(method: Callable) -> Callable:
    """Run a method under the lock, on data that includes changes made by another process."""

    @wraps(method)
    def wrapper(self: "JobTracker", *args: Any, **kwargs: Any) -> Any:
        with self._lock:
            # Methods call each other, so only the outermost one takes the lock shared with other processes.
            if self._depth:
                return method(self, *args, **kwargs)
            self._depth += 1
            try:
                with only_one_process(self.path.with_suffix(".lock")):
                    if self._file_signature() != self._signature:
                        self._load()
                    return method(self, *args, **kwargs)
            finally:
                self._depth -= 1

    return wrapper


class JobTracker:
    """Stores per-job application outcomes and per-day run history in JSON."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or config.APPLIED_JOBS_FILE
        self.data: dict = self._empty()
        self.revision = 0
        self._lock = threading.RLock()
        self._depth = 0
        self._signature: tuple[int, int] | None = None
        self._load()

    @staticmethod
    def _empty() -> dict:
        return {
            "runs": {},
            "jobs": {},
            "history": [],
            "session": {},
            "sessions": {},
            "open": {},
            "scores": {},
            "refresh": {},
            "refreshes": {},
        }

    def _file_signature(self) -> tuple[int, int] | None:
        try:
            info = self.path.stat()
            return info.st_mtime_ns, info.st_size
        except FileNotFoundError:
            return None

    def _load(self) -> None:
        signature = self._file_signature()
        # Read before clearing anything: if this fails, the history already in memory must survive.
        content = retry_if_busy(self.path.read_bytes) if signature else b"{}"
        self.revision += 1
        self._signature = signature
        self.data = self._empty()
        try:
            loaded = json.loads(content)
            if isinstance(loaded, dict):
                for key, default in self._empty().items():
                    if isinstance(loaded.get(key), type(default)):
                        self.data[key] = loaded[key]
                # Promote legacy single-portal Naukri session & refresh entries without losing them.
                if self.data["session"] and DEFAULT_PORTAL_ID not in self.data["sessions"]:
                    self.data["sessions"][DEFAULT_PORTAL_ID] = dict(self.data["session"])
                if self.data["refresh"] and DEFAULT_PORTAL_ID not in self.data["refreshes"]:
                    self.data["refreshes"][DEFAULT_PORTAL_ID] = dict(self.data["refresh"])
        except ValueError as exc:
            # Keep the damaged file: the next save would otherwise overwrite the only copy.
            backup = self.path.with_suffix(f".corrupt-{datetime.now():%Y%m%d%H%M%S}")
            retry_if_busy(lambda: os.replace(self.path, backup))
            logger.error("Job history could not be read (%s). It was kept as %s.", exc, backup.name)
            self._signature = None

    def _lookup_key(self, job_id: str, platform: str | None = None) -> str:
        raw = str(job_id)
        portal = (platform or "").strip().lower()
        if portal and portal != DEFAULT_PORTAL_ID:
            prefixed = make_job_id(portal, raw)
            if prefixed in self.data["jobs"]:
                return prefixed
            if raw in self.data["jobs"] and record_platform(self.data["jobs"][raw]) == portal:
                return raw
            return prefixed
        if raw in self.data["jobs"]:
            return raw
        if not portal or portal == DEFAULT_PORTAL_ID:
            bare = raw.removeprefix(f"{DEFAULT_PORTAL_ID}:")
            if bare in self.data["jobs"]:
                return bare
            prefixed = f"{DEFAULT_PORTAL_ID}:{bare}"
            if prefixed in self.data["jobs"]:
                return prefixed
        return make_job_id(portal, raw) if portal else raw

    def save(self) -> None:
        """Atomically persist tracker state to disk."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".tmp")
        with tmp_path.open("w", encoding="utf-8") as fh:
            json.dump(self.data, fh, indent=2, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())  # or a power cut could leave an empty file behind
        retry_if_busy(lambda: os.replace(tmp_path, self.path))
        self._signature = self._file_signature()
        self.revision += 1

    @staticmethod
    def today_key() -> str:
        return date.today().isoformat()

    @_synced
    def already_processed(self, job_id: str, platform: str | None = None) -> bool:
        """Return True if job_id already has a terminal applied/skipped outcome."""
        key = self._lookup_key(job_id, platform)
        record = self.data["jobs"].get(key)
        if not record:
            return False
        # Older versions saved temporary blocks as permanent "external" skips.
        if "403 access denied" in str(record.get("reason", "")).lower():
            return False
        # A job the user is already tracking past "saved" must not be applied to again.
        if record.get("stage") not in (None, "saved"):
            return True
        return record.get("status") in TERMINAL_SKIP_STATUSES

    @_synced
    def find_cross_portal_duplicate(
        self,
        company: str,
        title: str,
        platform: str,
        *,
        window_days: int | None = None,
    ) -> dict | None:
        """Return an earlier application from another portal for the same role within window_days."""
        days = config.CROSS_PORTAL_DEDUPE_DAYS if window_days is None else window_days
        if days <= 0:
            return None
        target_key = make_dedupe_key(company, title)
        if not target_key:
            return None
        current_portal = (platform or DEFAULT_PORTAL_ID).strip().lower()
        cutoff = date.today() - timedelta(days=days)
        for record in self.data["jobs"].values():
            other_portal = record_platform(record)
            if other_portal == current_portal:
                continue
            status = str(record.get("status") or "")
            stage = effective_stage(record)
            if status not in CROSS_PORTAL_DEDUPE_STATUSES and stage not in CROSS_PORTAL_DEDUPE_STAGES:
                continue
            existing_key = str(record.get("dedupe_key") or "") or make_dedupe_key(
                str(record.get("company") or ""), str(record.get("title") or "")
            )
            if existing_key != target_key:
                continue
            stamp = applied_on(record) or str(record.get("timestamp") or "")
            if stamp:
                try:
                    if datetime.fromisoformat(stamp).date() < cutoff:
                        continue
                except ValueError:
                    pass
            return dict(record)
        return None

    @_synced
    def get_today_applied_count(self, day: str | None = None, platform: str | None = None) -> int:
        """Count jobs marked 'applied' on the given calendar day (default today)."""
        target_day = day or self.today_key()
        target_portal = platform.strip().lower() if platform else None
        count = 0
        for record in self.data["jobs"].values():
            if target_portal and record_platform(record) != target_portal:
                continue
            if record.get("status") == "applied" and str(record.get("timestamp", "")).startswith(target_day):
                count += 1
        return count

    @_synced
    def get_today_cap_usage(self, platform: str | None = None) -> int:
        """Count today's applications against the cap, including ones that may have gone through."""
        today = self.today_key()
        target_portal = platform.strip().lower() if platform else None
        return sum(
            (target_portal is None or record_platform(record) == target_portal)
            and record.get("status") in CAP_STATUSES
            and str(record.get("timestamp", "")).startswith(today)
            for record in self.data["jobs"].values()
        )

    @_synced
    def get_jobs_by_day(self, day: str | None = None, status: str | None = "applied", platform: str | None = None) -> list[dict]:
        """Return job records for a YYYY-MM-DD day (or "all"), optionally filtered by status or portal."""
        target_day = day or self.today_key()
        target_portal = platform.strip().lower() if platform else None
        results: list[dict] = []
        for job_id, record in self.data["jobs"].items():
            ts = str(record.get("timestamp", ""))
            if target_day != "all" and not ts.startswith(target_day):
                continue
            if status is not None and record.get("status") != status:
                continue
            if target_portal and record_platform(record) != target_portal:
                continue
            item = dict(record)
            item.setdefault("job_id", job_id)
            item.setdefault("platform", record_platform(record))
            results.append(item)
        results.sort(key=lambda r: str(r.get("timestamp", "")), reverse=True)
        return results

    @_synced
    def get_available_days(self) -> list[str]:
        """Return sorted (newest-first) YYYY-MM-DD dates present in the tracker, including today."""
        days = {self.today_key()}
        for record in self.data["jobs"].values():
            ts = str(record.get("timestamp", ""))
            if len(ts) >= 10 and ts[4] == "-" and ts[7] == "-":
                days.add(ts[:10])
        return sorted(days, reverse=True)

    def remaining_daily_quota(self, daily_cap: int | None = None, platform: str | None = None) -> int:
        cap = config.DAILY_CAP if daily_cap is None else daily_cap
        return max(0, cap - self.get_today_cap_usage(platform=platform))

    @_synced
    def has_completed_run_today(self, day: str | None = None, platform: str | None = None) -> bool:
        """Return True when a live run already completed today (Task Scheduler guard)."""
        target_day = day or self.today_key()
        run_info = self.data["runs"].get(target_day)
        if not run_info:
            return False
        if platform:
            portal_runs = run_info.get("portals")
            if isinstance(portal_runs, dict) and platform in portal_runs:
                return portal_runs[platform].get("status") == "completed"
        return run_info.get("status") == "completed"

    @_synced
    def mark_run_started(self, *, dry_run: bool = False, platform: str | None = None) -> None:
        if dry_run:
            return
        day = self.today_key()
        existing = self.data["runs"].get(day, {})
        now = datetime.now().isoformat(timespec="seconds")
        portals = dict(existing.get("portals") or {}) if isinstance(existing.get("portals"), dict) else {}
        if platform:
            portals[platform] = {
                "started_at": (portals.get(platform) or {}).get("started_at") or now,
                "completed_at": (portals.get(platform) or {}).get("completed_at"),
                "applied_count": self.get_today_applied_count(day, platform=platform),
                "status": "in_progress",
            }
        self.data["runs"][day] = {
            "started_at": existing.get("started_at") or now,
            "completed_at": existing.get("completed_at"),
            "applied_count": self.get_today_applied_count(day),
            "status": "in_progress",
            **({"portals": portals} if portals else {}),
        }
        self.save()

    @_synced
    def mark_run_completed(self, *, status: str = "completed", dry_run: bool = False, platform: str | None = None) -> None:
        if dry_run:
            return
        day = self.today_key()
        existing = self.data["runs"].get(day, {})
        now = datetime.now().isoformat(timespec="seconds")
        portals = dict(existing.get("portals") or {}) if isinstance(existing.get("portals"), dict) else {}
        if platform:
            portals[platform] = {
                "started_at": (portals.get(platform) or {}).get("started_at") or now,
                "completed_at": now,
                "applied_count": self.get_today_applied_count(day, platform=platform),
                "status": status,
            }
        self.data["runs"][day] = {
            "started_at": existing.get("started_at") or now,
            "completed_at": now,
            "applied_count": self.get_today_applied_count(day),
            "status": status,
            **({"portals": portals} if portals else {}),
        }
        self.save()

    @_synced
    def record_job(
        self,
        *,
        job_id: str,
        title: str,
        company: str,
        url: str,
        query: str,
        status: str,
        reason: str = "",
        run: dict | None = None,
        description: str = "",
        platform: str = DEFAULT_PORTAL_ID,
        external_job_id: str = "",
    ) -> None:
        """Save a job's outcome and, if given, the progress of the run it belongs to."""
        portal = (platform or DEFAULT_PORTAL_ID).strip().lower()
        key = self._lookup_key(job_id, portal)
        if (self.data["open"].get("job") or {}).get("job_id") in (str(job_id), key):
            del self.data["open"]["job"]
        if run:
            self.data["open"]["run"] = run
        previous = self.data["jobs"].get(key, {})
        if previous.get("status") == "unconfirmed" and status not in CAP_STATUSES:
            # The earlier click may have gone through, so a retry must not give its quota back.
            if status == "already_applied_on_site":
                previous.update(status="applied", reason=f"Confirmed on {portal_display_name(portal)} after an earlier attempt")
            self.save()
            return
        kept = {field: previous[field] for field in USER_FIELDS if field in previous}
        # Kept for interview preparation; an empty read on a later visit keeps the earlier text.
        kept_description = description.strip()[:MAX_DESCRIPTION] or previous.get("description", "")
        if kept_description:
            kept["description"] = kept_description
        if kept.get("stage") == "saved" and status in APPLIED_STATUSES:
            del kept["stage"]
        ext_id = external_job_id.strip() if external_job_id else str(job_id).removeprefix(f"{portal}:")
        dedupe_key = make_dedupe_key(company, title)
        self.data["jobs"][key] = {
            **kept,
            "job_id": key,
            "platform": portal,
            "external_job_id": ext_id,
            **({"dedupe_key": dedupe_key} if dedupe_key else {}),
            "title": title,
            "company": company,
            "url": url,
            "query": query,
            "status": status,
            "reason": reason,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        }
        self.save()

    @_synced
    def get_job(self, job_id: str, platform: str | None = None) -> dict | None:
        key = self._lookup_key(job_id, platform)
        record = self.data["jobs"].get(key)
        return dict(record) if record else None

    @_synced
    def set_dismissed(self, job_id: str, dismissed: bool = True) -> None:
        """Mark a job as dismissed from Action Required while keeping it in history."""
        key = self._lookup_key(job_id)
        record = self.data["jobs"].get(key)
        if record is None:
            raise ValueError("That job is no longer in your history.")
        if dismissed:
            record["dismissed"] = True
        else:
            record.pop("dismissed", None)
        self.save()

    @_synced
    def set_stage(self, job_id: str, stage: str, interview_at: str | None = None) -> None:
        """Move a job to a stage. `interview_at` is a local ISO date and time, for interviews only."""
        if stage not in STAGES:
            raise ValueError(f"Unknown stage: {stage}")
        key = self._lookup_key(job_id)
        record = self.data["jobs"].get(key)
        if record is None:
            raise ValueError("That job is no longer in your history.")
        if interview_at:
            record["interview_at"] = datetime.fromisoformat(interview_at).isoformat(timespec="minutes")
        record["stage"] = stage
        now = datetime.now().isoformat(timespec="seconds")
        stages = record.setdefault("stages", {})
        stages.setdefault(stage, now)
        if stage != "saved" and record.get("status") not in APPLIED_STATUSES:
            # The user applied to this one themselves, for example on a company site.
            stages.setdefault("applied", now)
        self.save()

    @_synced
    def set_prep(self, job_id: str, prep: dict) -> None:
        """Save interview preparation for a job, or the reason it could not be made."""
        key = self._lookup_key(job_id)
        record = self.data["jobs"].get(key)
        if record is None:
            raise ValueError("That job is no longer in your history.")
        record["prep"] = {**prep, "made_at": datetime.now().isoformat(timespec="seconds")}
        self.save()

    @_synced
    def add_application(
        self,
        *,
        title: str,
        company: str,
        url: str = "",
        stage: str = "applied",
        day: str = "",
        platform: str = "manual",
    ) -> str:
        """Add a job the user applied to themselves."""
        if not title.strip() or not company.strip():
            raise ValueError("Enter both a job title and a company.")
        if url and not url.startswith(("https://", "http://")):
            raise ValueError("The link must start with https://")
        if stage not in STAGES:
            raise ValueError(f"Unknown stage: {stage}")
        chosen = date.fromisoformat(day) if day else date.today()
        if chosen > date.today():
            raise ValueError("The date cannot be in the future.")
        when = datetime.combine(chosen, datetime.now().time()).isoformat(timespec="seconds")
        job_id = f"manual-{uuid.uuid4().hex[:12]}"
        portal = (platform or "manual").strip().lower()
        dedupe_key = make_dedupe_key(company.strip(), title.strip())
        self.data["jobs"][job_id] = {
            "job_id": job_id,
            "platform": portal,
            **({"dedupe_key": dedupe_key} if dedupe_key else {}),
            "title": title.strip(),
            "company": company.strip(),
            "url": url.strip(),
            "query": "",
            "status": "manual",
            "reason": "",
            "timestamp": when,
            "stage": stage,
            "stages": {stage: when} if stage == "saved" else {"applied": when, stage: when},
            "manual": True,
        }
        self.save()
        return job_id

    @_synced
    def remove_application(self, job_id: str) -> None:
        """Remove a job the user added. Jobs the app handled stay, so they are not applied to twice."""
        record = self.data["jobs"].get(str(job_id))
        if not record or not record.get("manual"):
            raise ValueError("Only applications you added yourself can be removed.")
        del self.data["jobs"][str(job_id)]
        self.save()

    # What is in progress is written down first, so a crash or power cut loses nothing.
    @_synced
    def begin_application(
        self,
        *,
        job_id: str,
        title: str,
        company: str,
        url: str,
        query: str,
        platform: str = DEFAULT_PORTAL_ID,
        external_job_id: str = "",
    ) -> None:
        """Note that Apply is about to be clicked. `record_job` replaces the note with the outcome."""
        portal = (platform or DEFAULT_PORTAL_ID).strip().lower()
        key = self._lookup_key(job_id, portal)
        self.data["open"]["job"] = {
            "job_id": key,
            "platform": portal,
            "external_job_id": external_job_id or str(job_id).removeprefix(f"{portal}:"),
            "title": title,
            "company": company,
            "url": url,
            "query": query,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
        }
        self.save()

    @_synced
    def is_applying(self) -> bool:
        return "job" in self.data["open"]

    @_synced
    def begin_run(self, run: dict) -> None:
        self.data["open"]["run"] = run
        self.save()

    @_synced
    def recover_interrupted(self) -> bool:
        """Keep what a run was doing when the app was closed or crashed. Only call while no run is active."""
        job, run = self.data["open"].get("job"), self.data["open"].get("run")
        if job:
            portal = str(job.get("platform") or DEFAULT_PORTAL_ID)
            self.record_job(
                **{key: job[key] for key in ("job_id", "title", "company", "url", "query")},
                platform=portal,
                external_job_id=str(job.get("external_job_id") or ""),
                status="unconfirmed",
                reason=f"The app closed before {portal_display_name(portal)} confirmed it",
            )
            # It belongs to the day it was clicked, which is what the daily limit counts.
            resolved_key = self._lookup_key(job["job_id"], portal)
            self.data["jobs"][resolved_key]["timestamp"] = job["timestamp"]
        if run:
            del self.data["open"]["run"]
            self.data["history"] = [*self.data["history"], {**run, "status": "failed"}][-MAX_RUN_HISTORY:]
        if job or run:
            self.save()
        return bool(job or run)

    @_synced
    def add_run(self, run: dict) -> None:
        if (self.data["open"].get("run") or {}).get("started_at") == run["started_at"]:
            del self.data["open"]["run"]
        self.data["history"] = [*self.data["history"], run][-MAX_RUN_HISTORY:]
        self.save()

    @_synced
    def get_runs(self) -> list[dict]:
        """Return past runs, newest first."""
        return [dict(run) for run in reversed(self.data["history"])]

    @_synced
    def set_session(self, logged_in: bool, platform: str = DEFAULT_PORTAL_ID) -> None:
        portal = (platform or DEFAULT_PORTAL_ID).strip().lower()
        entry = {"logged_in": logged_in, "checked_at": datetime.now().isoformat(timespec="seconds")}
        self.data["sessions"][portal] = entry
        if portal == DEFAULT_PORTAL_ID:
            self.data["session"] = dict(entry)
        self.save()

    # Resume matches are remembered, so a job is opened and scored once, not on every run.
    @_synced
    def save_scores(self, key: str, scores: dict[str, tuple[int, str]]) -> None:
        """Remember how well jobs match. `key` stands for the resume they were compared with."""
        today = date.today()
        oldest = date.fromordinal(today.toordinal() - SCORES_KEPT_DAYS).isoformat()
        kept = {job_id: item for job_id, item in self.data["scores"].items() if item.get("day", "") >= oldest}
        for job_id, (score, reason) in scores.items():
            kept[str(job_id)] = {"key": key, "score": score, "reason": reason, "day": today.isoformat()}
        self.data["scores"] = kept
        self.save()

    @_synced
    def get_score(self, key: str, job_id: str) -> tuple[int, str] | None:
        item = self.data["scores"].get(str(job_id))
        return (item["score"], item["reason"]) if item and item.get("key") == key else None

    @_synced
    def set_refresh(self, worked: bool, platform: str = DEFAULT_PORTAL_ID) -> None:
        """Remember whether the last profile refresh worked for a portal, and when one last did."""
        portal = (platform or DEFAULT_PORTAL_ID).strip().lower()
        now = datetime.now().isoformat(timespec="seconds")
        previous = self.data["refreshes"].get(portal) or (self.data["refresh"] if portal == DEFAULT_PORTAL_ID else {})
        last = now if worked else previous.get("last_success")
        entry = {"ok": worked, "at": now, "last_success": last}
        self.data["refreshes"][portal] = entry
        if portal == DEFAULT_PORTAL_ID:
            self.data["refresh"] = dict(entry)
        self.save()

    @_synced
    def get_refresh(self, platform: str = DEFAULT_PORTAL_ID) -> dict:
        portal = (platform or DEFAULT_PORTAL_ID).strip().lower()
        found = self.data["refreshes"].get(portal)
        if found:
            return dict(found)
        return dict(self.data["refresh"]) if portal == DEFAULT_PORTAL_ID else {}

    @_synced
    def get_refreshes(self) -> dict[str, dict]:
        return {portal: dict(info) for portal, info in self.data["refreshes"].items()}

    @_synced
    def get_session(self, platform: str = DEFAULT_PORTAL_ID) -> dict:
        portal = (platform or DEFAULT_PORTAL_ID).strip().lower()
        found = self.data["sessions"].get(portal)
        if found:
            return dict(found)
        return dict(self.data["session"]) if portal == DEFAULT_PORTAL_ID else {}

    @_synced
    def get_sessions(self) -> dict[str, dict]:
        return {portal: dict(info) for portal, info in self.data["sessions"].items()}
