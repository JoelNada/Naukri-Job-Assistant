"""Job history labels and CSV export."""

from __future__ import annotations

import csv
import re
from pathlib import Path
from typing import Any, Iterable

from core.portals.registry import portal_display_name
from core.tracker import record_platform

STATUS_LABELS = {
    "applied": "Applied",
    "unconfirmed": "Not confirmed",
    "dry_run": "Dry run",
    "already_applied_on_site": "Already applied",
    "skipped_external": "Company site",
    "skipped_low_match": "Low match",
    "skipped_unknown_question": "Unknown question",
    "skipped_cross_portal_duplicate": "Duplicate (other portal)",
    "skipped_filtered": "Filtered out",
    "ai_limit": "AI limit reached",
    "blocked": "Blocked by portal",
    "failed": "Failed",
    "manual": "Added by you",
}


def status_label(status: str) -> str:
    return STATUS_LABELS.get(status, status.replace("_", " ").capitalize())


def match_percent(reason: str) -> str:
    """Return the resume match recorded in a job's reason, such as '72%', or an empty string."""
    found = re.match(r"^\[?(\d+)\s*%\s*match\b", (reason or "").strip(), re.IGNORECASE)
    return f"{found.group(1)}%" if found else ""


def _safe_cell(value: Any) -> str:
    """Stop spreadsheets from running text taken from job pages as a formula."""
    text = "" if value is None else str(value)
    if text.startswith(("=", "+", "-", "@", "\t", "\r", "\n")) or text.lstrip().startswith(("=", "+", "-", "@")):
        return f"'{text}"
    return text


def export_jobs_csv(jobs: Iterable[dict[str, Any]], path: str | Path) -> None:
    # utf-8-sig lets Excel show non-English characters correctly.
    with open(path, "w", newline="", encoding="utf-8-sig") as fh:
        writer = csv.writer(fh)
        writer.writerow(["Portal", "Job ID", "Title", "Company", "Status", "Match", "Reason", "Date", "Link"])
        for job in jobs:
            reason = str(job.get("reason") or "")
            platform = record_platform(job)
            raw_url = str(job.get("url") or "").strip()
            safe_url = raw_url if raw_url.startswith(("https://", "http://")) else ""
            row = [
                portal_display_name(platform),
                job.get("job_id"),
                job.get("title"),
                job.get("company"),
                status_label(str(job.get("status") or "")),
                match_percent(reason),
                reason,
                str(job.get("timestamp") or "").replace("T", " "),
                safe_url,
            ]
            writer.writerow([_safe_cell(value) for value in row])
