"""Turns job history into the figures shown on the dashboard and Analytics pages."""

from __future__ import annotations

from collections import Counter
from datetime import date, datetime, timedelta
from typing import Any, Iterable

from core.job_export import match_percent, status_label
from core.portals.registry import portal_display_name
from core.tracker import STAGES, applied_on, effective_stage, record_platform

RANGES = (7, 30, 90)
PERIOD_DAYS = 30


def job_view(record: dict[str, Any]) -> dict[str, Any]:
    """Return the fields the interface shows for one job."""
    status = str(record.get("status") or "")
    platform = record_platform(record)
    return {
        "id": str(record.get("job_id") or ""),
        "platform": platform,
        "platformLabel": portal_display_name(platform),
        "title": str(record.get("title") or "Untitled role"),
        "company": str(record.get("company") or "Unknown company"),
        "status": status,
        "statusLabel": status_label(status),
        "stage": effective_stage(record),
        "match": match_percent(str(record.get("reason") or "")),
        "reason": str(record.get("reason") or ""),
        "seenOn": record.get("timestamp"),
        "appliedOn": applied_on(record),
        "interviewAt": record.get("interview_at") if effective_stage(record) == "interview" else None,
        "hasLink": str(record.get("url") or "").startswith(("https://", "http://")),
        "manual": bool(record.get("manual")),
        "dismissed": bool(record.get("dismissed")),
        "prep": record.get("prep") if isinstance(record.get("prep"), dict) else None,
    }


def _parse_date(stamp: Any) -> date | None:
    if not stamp or not isinstance(stamp, str):
        return None
    try:
        return datetime.fromisoformat(stamp).date()
    except ValueError:
        return None


def _days(stamps: Iterable[str | None]) -> Counter[date]:
    return Counter(day for stamp in stamps if (day := _parse_date(stamp)) is not None)


def _between(days: Counter[date], today: date, newest: int, oldest: int) -> int:
    """Count entries from `oldest` days ago up to `newest` days ago, inclusive."""
    return sum(n for day, n in days.items() if newest <= (today - day).days <= oldest)


def build_insights(records: list[dict[str, Any]], today: date | None = None) -> dict[str, Any]:
    today = today or date.today()
    sent = _days(applied_on(r) for r in records)
    by_kpi = {
        "applications": sent,
        "interviews": _days((r.get("stages") or {}).get("interview") for r in records),
        "offers": _days((r.get("stages") or {}).get("offer") for r in records),
        "rejections": _days((r.get("stages") or {}).get("rejected") for r in records),
    }
    recent = [
        r
        for r in records
        if r.get("status") != "manual"
        and (seen := _parse_date(r.get("timestamp"))) is not None
        and 0 <= (today - seen).days < PERIOD_DAYS
    ]
    stages = Counter(effective_stage(r) for r in records)
    applied_by_portal = Counter(record_platform(r) for r in records if applied_on(r))
    return {
        "kpis": {
            name: {
                "value": _between(days, today, 0, PERIOD_DAYS - 1),
                "previous": _between(days, today, PERIOD_DAYS, 2 * PERIOD_DAYS - 1),
            }
            for name, days in by_kpi.items()
        },
        "activity": {
            str(span): [
                {"date": day.isoformat(), "count": sent[day]}
                for day in (today - timedelta(days=offset) for offset in range(span - 1, -1, -1))
            ]
            for span in RANGES
        },
        "pipeline": {stage: stages[stage] for stage in STAGES},
        "outcomes": [
            {"label": status_label(s), "count": n}
            for s, n in Counter(str(r.get("status") or "") for r in recent if r.get("status")).most_common()
        ],
        "keywords": [
            {"label": q, "count": n} for q, n in Counter(r["query"] for r in recent if r.get("query") and r.get("status") == "applied").most_common(8)
        ],
        "portals": [
            {"label": portal_display_name(portal), "count": count} for portal, count in applied_by_portal.most_common()
        ],
    }
