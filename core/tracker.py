"""Persistent JSON tracker for applied/skipped jobs and daily execution caps."""

from __future__ import annotations

import json
import logging
import os
import threading
import uuid
from datetime import date, datetime
from functools import wraps
from pathlib import Path
from typing import Any, Callable

import config
from core.file_access import only_one_process, retry_if_busy

logger = logging.getLogger(__name__)

# Statuses that use up the daily cap. "unconfirmed" counts because it may have been submitted.
CAP_STATUSES = {"applied", "unconfirmed"}

TERMINAL_SKIP_STATUSES = {
    "applied",
    "skipped_external",
    "already_applied_on_site",
}


# Where an application stands. The app sets "applied"; the user moves jobs through the rest.
STAGES = ("saved", "applied", "under_review", "interview", "offer", "rejected")
APPLIED_STATUSES = {"applied", "already_applied_on_site"}
USER_FIELDS = ("stage", "stages", "interview_at", "manual", "prep")
MAX_DESCRIPTION = 4000
MAX_RUN_HISTORY = 200
SCORES_KEPT_DAYS = 60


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
        return {"runs": {}, "jobs": {}, "history": [], "session": {}, "open": {}, "scores": {}, "refresh": {}}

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
        except ValueError as exc:
            # Keep the damaged file: the next save would otherwise overwrite the only copy.
            backup = self.path.with_suffix(f".corrupt-{datetime.now():%Y%m%d%H%M%S}")
            retry_if_busy(lambda: os.replace(self.path, backup))
            logger.error("Job history could not be read (%s). It was kept as %s.", exc, backup.name)
            self._signature = None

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
    def already_processed(self, job_id: str) -> bool:
        """Return True if job_id already has a terminal applied/skipped outcome."""
        record = self.data["jobs"].get(str(job_id))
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
    def get_today_applied_count(self, day: str | None = None) -> int:
        """Count jobs marked 'applied' on the given calendar day (default today)."""
        target_day = day or self.today_key()
        count = 0
        for record in self.data["jobs"].values():
            if record.get("status") == "applied" and str(record.get("timestamp", "")).startswith(target_day):
                count += 1
        return count

    @_synced
    def get_today_cap_usage(self) -> int:
        """Count today's applications against the cap, including ones that may have gone through."""
        today = self.today_key()
        return sum(
            record.get("status") in CAP_STATUSES and str(record.get("timestamp", "")).startswith(today)
            for record in self.data["jobs"].values()
        )

    @_synced
    def get_jobs_by_day(self, day: str | None = None, status: str | None = "applied") -> list[dict]:
        """Return job records for a YYYY-MM-DD day (or "all"), optionally filtered by status."""
        target_day = day or self.today_key()
        results: list[dict] = []
        for job_id, record in self.data["jobs"].items():
            ts = str(record.get("timestamp", ""))
            if target_day != "all" and not ts.startswith(target_day):
                continue
            if status is not None and record.get("status") != status:
                continue
            item = dict(record)
            item.setdefault("job_id", job_id)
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

    def remaining_daily_quota(self, daily_cap: int | None = None) -> int:
        cap = config.DAILY_CAP if daily_cap is None else daily_cap
        return max(0, cap - self.get_today_cap_usage())

    @_synced
    def has_completed_run_today(self, day: str | None = None) -> bool:
        """Return True when a live run already completed today (Task Scheduler guard)."""
        target_day = day or self.today_key()
        run_info = self.data["runs"].get(target_day)
        if not run_info:
            return False
        return run_info.get("status") == "completed"

    @_synced
    def mark_run_started(self, *, dry_run: bool = False) -> None:
        if dry_run:
            return
        day = self.today_key()
        existing = self.data["runs"].get(day, {})
        self.data["runs"][day] = {
            "started_at": existing.get("started_at") or datetime.now().isoformat(timespec="seconds"),
            "completed_at": existing.get("completed_at"),
            "applied_count": self.get_today_applied_count(day),
            "status": "in_progress",
        }
        self.save()

    @_synced
    def mark_run_completed(self, *, status: str = "completed", dry_run: bool = False) -> None:
        if dry_run:
            return
        day = self.today_key()
        existing = self.data["runs"].get(day, {})
        self.data["runs"][day] = {
            "started_at": existing.get("started_at") or datetime.now().isoformat(timespec="seconds"),
            "completed_at": datetime.now().isoformat(timespec="seconds"),
            "applied_count": self.get_today_applied_count(day),
            "status": status,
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
    ) -> None:
        """Save a job's outcome and, if given, the progress of the run it belongs to."""
        if self.data["open"].get("job", {}).get("job_id") == str(job_id):
            del self.data["open"]["job"]
        if run:
            self.data["open"]["run"] = run
        previous = self.data["jobs"].get(str(job_id), {})
        if previous.get("status") == "unconfirmed" and status not in CAP_STATUSES:
            # The earlier click may have gone through, so a retry must not give its quota back.
            if status == "already_applied_on_site":
                previous.update(status="applied", reason="Confirmed on Naukri after an earlier attempt")
            self.save()
            return
        kept = {key: previous[key] for key in USER_FIELDS if key in previous}
        # Kept for interview preparation; an empty read on a later visit keeps the earlier text.
        kept_description = description.strip()[:MAX_DESCRIPTION] or previous.get("description", "")
        if kept_description:
            kept["description"] = kept_description
        if kept.get("stage") == "saved" and status in APPLIED_STATUSES:
            del kept["stage"]
        self.data["jobs"][str(job_id)] = {
            **kept,
            "job_id": str(job_id),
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
    def get_job(self, job_id: str) -> dict | None:
        record = self.data["jobs"].get(str(job_id))
        return dict(record) if record else None

    @_synced
    def set_stage(self, job_id: str, stage: str, interview_at: str | None = None) -> None:
        """Move a job to a stage. `interview_at` is a local ISO date and time, for interviews only."""
        if stage not in STAGES:
            raise ValueError(f"Unknown stage: {stage}")
        record = self.data["jobs"].get(str(job_id))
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
        record = self.data["jobs"].get(str(job_id))
        if record is None:
            raise ValueError("That job is no longer in your history.")
        record["prep"] = {**prep, "made_at": datetime.now().isoformat(timespec="seconds")}
        self.save()

    @_synced
    def add_application(self, *, title: str, company: str, url: str = "", stage: str = "applied", day: str = "") -> str:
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
        self.data["jobs"][job_id] = {
            "job_id": job_id,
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
    def begin_application(self, *, job_id: str, title: str, company: str, url: str, query: str) -> None:
        """Note that Apply is about to be clicked. `record_job` replaces the note with the outcome."""
        self.data["open"]["job"] = {
            "job_id": str(job_id),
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
            self.record_job(
                **{key: job[key] for key in ("job_id", "title", "company", "url", "query")},
                status="unconfirmed",
                reason="The app closed before Naukri confirmed it",
            )
            # It belongs to the day it was clicked, which is what the daily limit counts.
            self.data["jobs"][job["job_id"]]["timestamp"] = job["timestamp"]
        if run:
            del self.data["open"]["run"]
            self.data["history"] = [*self.data["history"], {**run, "status": "failed"}][-MAX_RUN_HISTORY:]
        if job or run:
            self.save()
        return bool(job or run)

    @_synced
    def add_run(self, run: dict) -> None:
        if self.data["open"].get("run", {}).get("started_at") == run["started_at"]:
            del self.data["open"]["run"]
        self.data["history"] = [*self.data["history"], run][-MAX_RUN_HISTORY:]
        self.save()

    @_synced
    def get_runs(self) -> list[dict]:
        """Return past runs, newest first."""
        return [dict(run) for run in reversed(self.data["history"])]

    @_synced
    def set_session(self, logged_in: bool) -> None:
        self.data["session"] = {"logged_in": logged_in, "checked_at": datetime.now().isoformat(timespec="seconds")}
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
    def set_refresh(self, worked: bool) -> None:
        """Remember whether the last Naukri profile refresh worked, and when one last did."""
        now = datetime.now().isoformat(timespec="seconds")
        last = now if worked else self.data["refresh"].get("last_success")
        self.data["refresh"] = {"ok": worked, "at": now, "last_success": last}
        self.save()

    @_synced
    def get_refresh(self) -> dict:
        return dict(self.data["refresh"])

    @_synced
    def get_session(self) -> dict:
        return dict(self.data["session"])
