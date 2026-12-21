"""Structured file logging and the run summaries: an email through the user's Gmail, and optional Telegram."""

from __future__ import annotations

import html
import logging
import sys
import time
from datetime import date
from typing import Sequence

import requests

import config
from core import email_templates, gmail
from core.updates import UpdateChecker

logger = logging.getLogger(__name__)

LOG_FORMAT = "%(asctime)s [%(levelname)s] %(name)s: %(message)s"
LOG_RETENTION_DAYS = 30


def create_file_handler() -> logging.Handler:
    """Return a handler for today's log file, after deleting logs older than 30 days."""
    config.ensure_runtime_dirs()
    for old in config.LOGS_DIR.glob("naukri_bot_*.log"):
        try:
            if time.time() - old.stat().st_mtime > LOG_RETENTION_DAYS * 86_400:
                old.unlink()
        except OSError as exc:
            logger.debug("Could not delete old log %s: %s", old.name, exc)
    handler = logging.FileHandler(config.LOGS_DIR / f"naukri_bot_{date.today().isoformat()}.log", encoding="utf-8")
    handler.setFormatter(logging.Formatter(LOG_FORMAT))
    return handler


def setup_logging(*, verbose: bool = False) -> logging.Logger:
    """Configure daily file logging (safe under pythonw.exe where stdout may be None)."""
    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    root.handlers.clear()

    file_handler = create_file_handler()
    file_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
    root.addHandler(file_handler)

    if sys.stdout is not None:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
        console_handler.setFormatter(logging.Formatter(LOG_FORMAT))
        root.addHandler(console_handler)

    return root


def recipient() -> str:
    """Summaries go to the chosen address, or to the connected Gmail itself."""
    return config.NOTIFY_EMAIL_TO or config.GMAIL_ADDRESS


def _newer_release() -> dict | None:
    """Ask GitHub whether a newer version is out, so the summary can say so. Never stops the email."""
    try:
        return UpdateChecker().check()
    except Exception as exc:
        logger.info("Skipped the update notice: %s", exc)
        return None


def send_daily_summary(today_jobs: Sequence[dict], *, test: bool = False) -> str:
    """Email today's applications through the connected Gmail. Returns the address it went to."""
    context = email_templates.summary_context(today_jobs, update=_newer_release())
    subject = ("Test: " if test else "") + email_templates.summary_subject(context)
    to = recipient()
    html = email_templates.render_summary(context)
    gmail.send(to=to, subject=subject, html=html, text=email_templates.summary_text(context), images=email_templates.pictures_for(html))
    return to


def send_welcome(address: str, name: str) -> None:
    html = email_templates.render_welcome(name, address)
    gmail.send(
        to=address,
        subject="Welcome to Naukri Job Assistant",
        html=html,
        text=f"Welcome, {name or 'there'}. Gmail is connected, so a summary of each day's applications will arrive here after every run.",
        images=email_templates.pictures_for(html),
    )


def _send_telegram(subject: str, body: str) -> None:
    if not (config.TELEGRAM_BOT_TOKEN and config.TELEGRAM_CHAT_ID):
        return

    url = f"https://api.telegram.org/bot{config.TELEGRAM_BOT_TOKEN}/sendMessage"
    payload = {
        "chat_id": config.TELEGRAM_CHAT_ID,
        "text": f"{subject}\n\n{body}",
    }
    resp = requests.post(url, json=payload, timeout=15)
    resp.raise_for_status()
    logger.info("Sent Telegram notification to chat %s", config.TELEGRAM_CHAT_ID)


def send_problem_email(subject: str, body: str) -> None:
    """A short plain email, such as a daily run that could not finish, so the user hears of it."""
    paragraphs = "".join(f"<p>{html.escape(line)}</p>" for line in body.splitlines() if line.strip())
    gmail.send(to=recipient(), subject=subject, html=f"<!doctype html><html><body>{paragraphs}</body></html>", text=body)


def send_summary_notification(subject: str, body: str, today_jobs: Sequence[dict] | None = None, *, problem: bool = False) -> None:
    """Send the Gmail summary (or, with problem=True, a short note) when Gmail is connected and switched on, and
    Telegram, without raising on failure."""
    if (today_jobs is not None or problem) and config.EMAIL_SUMMARY_ENABLED and gmail.is_connected():
        try:
            if problem:
                send_problem_email(subject, body)
            else:
                send_daily_summary(today_jobs or [])
        except Exception as exc:
            logger.warning("Summary email failed: %s", exc)

    try:
        _send_telegram(subject, body)
    except Exception as exc:
        # Request errors quote the address, which contains the bot token.
        logger.warning("Telegram notification failed: %s", str(exc).replace(config.TELEGRAM_BOT_TOKEN or "\0", "***"))


def build_skipped_external_sections(
    skipped_jobs: Sequence[tuple[str, str, str]],
) -> tuple[str, str]:
    """Return (plain_text, html) sections for company-portal skipped jobs with clickable links."""
    if not skipped_jobs:
        return "", ""

    plain_lines = ["\n\nSkipped Company-Portal Jobs (Apply Manually):"]
    html_items = []
    for title, company, url in skipped_jobs:
        plain_lines.append(f"- {title} @ {company} ({url})")
        html_items.append(
            f'<li><strong>{html.escape(title)}</strong> @ {html.escape(company)} — '
            f'<a href="{html.escape(url, quote=True)}">Apply on Company Portal</a></li>'
        )
    html_section = (
        "<p><strong>Skipped Company-Portal Jobs (Apply Manually):</strong></p>"
        f"<ul>{''.join(html_items)}</ul>"
    )
    return "\n".join(plain_lines), html_section
