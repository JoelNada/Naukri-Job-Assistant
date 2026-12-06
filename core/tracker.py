"""Persistent JSON tracker for applied/skipped jobs and daily execution caps."""

from __future__ import annotations

import json
import os
from datetime import date, datetime
from pathlib import Path

import config

TERMINAL_SKIP_STATUSES = {
    "applied",
    "skipped_external",
    "already_applied_on_site",
}


class JobTracker:
    """Stores per-job application outcomes and per-day run history in JSON."""

    def __init__(self, path: Path | None = None) -> None:
        self.path = path or config.APPLIED_JOBS_FILE
        self.data: dict = {"runs": {}, "jobs": {}}
        self._load()

    def _load(self) -> None:
        if not self.path.exists():
            return
        try:
            with self.path.open("r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                self.data["runs"] = loaded.get("runs", {}) if isinstance(loaded.get("runs"), dict) else {}
                self.data["jobs"] = loaded.get("jobs", {}) if isinstance(loaded.get("jobs"), dict) else {}
        except (json.JSONDecodeError, OSError):
            self.data = {"runs": {}, "jobs": {}}

    def save(self) -> None:
        """Atomically persist tracker state to disk."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp_path = self.path.with_suffix(".tmp")
        with tmp_path.open("w", encoding="utf-8") as fh:
            json.dump(self.data, fh, indent=2, ensure_ascii=False)
        os.replace(tmp_path, self.path)

    @staticmethod
    def today_key() -> str:
        return date.today().isoformat()

    def already_processed(self, job_id: str) -> bool:
        """Return True if job_id already has a terminal applied/skipped outcome."""
        record = self.data["jobs"].get(str(job_id))
        if not record:
            return False
        return record.get("status") in TERMINAL_SKIP_STATUSES

    def get_today_applied_count(self, day: str | None = None) -> int:
        """Count jobs marked 'applied' on the given calendar day (default today)."""
        target_day = day or self.today_key()
        count = 0
        for record in self.data["jobs"].values():
            if record.get("status") == "applied" and str(record.get("timestamp", "")).startswith(target_day):
                count += 1
        return count

    def get_jobs_by_day(self, day: str | None = None, status: str | None = "applied") -> list[dict]:
        """Return job records for the given YYYY-MM-DD day, optionally filtered by status."""
        target_day = day or self.today_key()
        results: list[dict] = []
        for job_id, record in self.data["jobs"].items():
            ts = str(record.get("timestamp", ""))
            if not ts.startswith(target_day):
                continue
            if status is not None and record.get("status") != status:
                continue
            item = dict(record)
            item.setdefault("job_id", job_id)
            results.append(item)
        results.sort(key=lambda r: str(r.get("timestamp", "")), reverse=True)
        return results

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
        return max(0, cap - self.get_today_applied_count())

    def has_completed_run_today(self, day: str | None = None) -> bool:
        """Return True when a live run already completed today (Task Scheduler guard)."""
        target_day = day or self.today_key()
        run_info = self.data["runs"].get(target_day)
        if not run_info:
            return False
        return run_info.get("status") == "completed"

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
    ) -> None:
        self.data["jobs"][str(job_id)] = {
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
