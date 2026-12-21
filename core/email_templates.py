"""Fill the React Email templates (built into assets/emails by `npm --prefix ui run emails`) with real data."""

from __future__ import annotations

import re
import sys
import zlib
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined, select_autoescape

from core.job_export import match_percent
from core.portals.registry import portal_display_name
from core.tracker import record_platform

# Inside the packaged app the templates sit next to the executable's bundled data.
_BASE = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent.parent))
TEMPLATES_DIR = _BASE / "assets" / "emails"
LOGO_PATH = _BASE / "assets" / "app_icon.png"
IMAGES_DIR = TEMPLATES_DIR / "images"
# Letter badges in the summary get one of these, the same colour for the same company every day.
BADGE_COLOURS = ("#265a8f", "#d97a2b", "#0d5c4a", "#7b3fa8", "#a83426", "#2f7d6d")

_env = Environment(
    loader=FileSystemLoader(TEMPLATES_DIR),
    autoescape=select_autoescape(["html"]),
    undefined=StrictUndefined,
)

APPLIED = {"applied"}
SKIPPED = {"skipped_low_match", "skipped_unknown_question", "already_applied_on_site", "skipped_external", "dry_run"}
FAILED = {"failed", "blocked"}


def _safe_url(url: str) -> str:
    return url if url.startswith(("https://", "http://")) else ""


def _job(job: Mapping[str, Any]) -> dict[str, str]:
    match = match_percent(str(job.get("reason") or ""))
    company = str(job.get("company") or "")
    letter = next((ch for ch in company if ch.isalnum()), "?").upper()
    return {
        "title": str(job.get("title") or "Untitled job"),
        "company": company,
        "url": _safe_url(str(job.get("url") or "")),
        # The job site, then the match score: " \u2022 Foundit \u2022 82% match".
        "match": f" \u2022 {portal_display_name(record_platform(dict(job)))}" + (f" \u2022 {match} match" if match else ""),
        "initial": letter,
        "badge": BADGE_COLOURS[zlib.crc32(company.lower().encode()) % len(BADGE_COLOURS)],
    }


def summary_context(
    jobs: Iterable[Mapping[str, Any]], *, when: datetime | None = None, update: Mapping[str, Any] | None = None
) -> dict[str, Any]:
    """Build the daily summary from today's job records (as kept in applied_jobs.json).

    `update` is a newer release from core.updates ({"version", "url"}); the email then shows a download banner.
    """
    when = when or datetime.now()
    jobs = list(jobs)

    def having(statuses: set[str]) -> list[Mapping[str, Any]]:
        return [j for j in jobs if j.get("status") in statuses]

    action = having({"ai_limit"})
    context = {
        "date": f"{when.day} {when:%b %Y}",
        "finished_at": when.strftime("%I:%M %p").lstrip("0"),
        "scanned": len(jobs),
        "counts": {
            "applied": len(having(APPLIED)),
            "unconfirmed": len(having({"unconfirmed"})),
            "action": len(action),
            "skipped": len(having(SKIPPED)),
            "failed": len(having(FAILED)),
            "portal": len(having({"skipped_external"})),
        },
        "applied": [_job(j) for j in having(APPLIED)],
        "unconfirmed": [_job(j) for j in having({"unconfirmed"})],
        "portal": [_job(j) for j in having({"skipped_external"})],
        "action_needed": bool(action),
        "no_applied": not having(APPLIED),
        "update": {"version": str(update["version"]), "url": _safe_url(str(update.get("url") or ""))} if update else None,
    }
    return context


def summary_subject(context: Mapping[str, Any]) -> str:
    counts = context["counts"]
    extra = f", {counts['action']} need you" if counts["action"] else ""
    return f"Today's job applications: {counts['applied']} applied{extra}"


def summary_text(context: Mapping[str, Any]) -> str:
    """Plain-text version for mail apps that do not show HTML."""
    c = context["counts"]
    lines = [
        f"Today's applications, {context['date']}",
        f"Jobs looked at: {context['scanned']}",
        f"Applied: {c['applied']}  Need you: {c['action']}  Skipped: {c['skipped']}  Failed: {c['failed']}",
    ]
    for key, heading in (("applied", "Applied"), ("unconfirmed", "Not confirmed, please check on the job site"), ("portal", "Apply on the company site")):
        if context[key]:
            lines += ["", f"{heading}:"] + [f"- {j['title']} @ {j['company']} {j['url']}" for j in context[key]]
    if context["update"]:
        lines += ["", f"Version {context['update']['version']} is out: {context['update']['url']}"]
    return "\n".join(lines)


def render_summary(context: Mapping[str, Any]) -> str:
    return _env.get_template("daily_summary.html").render(**context)


def render_welcome(name: str, email: str) -> str:
    return _env.get_template("welcome.html").render(name=name or "there", email=email)


def pictures_for(html: str) -> dict[str, bytes]:
    """The pictures an email shows (cid:name), read from the app's files, to attach to it."""
    found: dict[str, bytes] = {}
    for name in sorted(set(re.findall(r'cid:([a-z0-9-]+)', html))):
        path = LOGO_PATH if name == "logo" else IMAGES_DIR / f"{name}.png"
        try:
            found[name] = path.read_bytes()
        except OSError:
            continue  # a missing picture leaves a blank spot, not a failed email
    return found
