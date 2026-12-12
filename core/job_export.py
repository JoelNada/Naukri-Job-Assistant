"""Job history labels and CSV export."""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any, Iterable

STATUS_LABELS = {
    "applied": "Applied",
    "unconfirmed": "Not confirmed",
    "dry_run": "Dry run",
    "already_applied_on_site": "Already applied",
    "skipped_external": "Company site",
    "skipped_low_match": "Low match",
    "skipped_unknown_question": "Unknown question",
    "ai_limit": "AI limit reached",
    "blocked": "Blocked by Naukri",
    "failed": "Failed",
    "manual": "Added by you",
}


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status.replace("_", " ").capitalize())


def match_percent(reason: str) -> str:
    """Return the resume match recorded in a job's reason, such as '72%', or an empty string."""
    found = re.search(r"(\d+)\s*%\s*match", reason or "", re.IGNORECASE)
    return f"{found.group(1)}%" if found else ""


def _safe_cell(value: Any) -> str:
    """Stop spreadsheets from running text taken from job pages as a formula."""
    text = str(value or "")
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text


def export_jobs_csv(jobs: Iterable[dict[str, Any]], path: str | Path) -> None:
    # utf-8-sig lets Excel show non-English characters correctly.
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Job ID", "Title", "Company", "Status", "Match", "Reason", "Date", "Link"])
        for job in jobs:
            reason = str(job.get("reason") or "")
            row = [
                job.get("job_id"),
                job.get("title"),
                job.get("company"),
                status_label(str(job.get("status") or "")),
                match_percent(reason),
                reason,
                str(job.get("timestamp") or "").replace("T", " "),
                job.get("url"),
            ]
            writer.writerow([_safe_cell(value) for value in row])
