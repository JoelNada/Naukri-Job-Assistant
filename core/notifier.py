"""Structured file logging and optional Email / Telegram summary notifications."""

from __future__ import annotations

import html
import logging
import smtplib
import ssl
import sys
from datetime import date
from email.message import EmailMessage
from typing import Sequence

import requests

import config

logger = logging.getLogger(__name__)


def setup_logging(*, verbose: bool = False) -> logging.Logger:
    """Configure daily file logging (safe under pythonw.exe where stdout may be None)."""
    config.ensure_runtime_dirs()
    log_path = config.LOGS_DIR / f"naukri_bot_{date.today().isoformat()}.log"

    root = logging.getLogger()
    root.setLevel(logging.DEBUG if verbose else logging.INFO)
    root.handlers.clear()

    formatter = logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s")

    file_handler = logging.FileHandler(log_path, encoding="utf-8")
    file_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
    file_handler.setFormatter(formatter)
    root.addHandler(file_handler)

    if sys.stdout is not None:
        console_handler = logging.StreamHandler(sys.stdout)
        console_handler.setLevel(logging.DEBUG if verbose else logging.INFO)
        console_handler.setFormatter(formatter)
        root.addHandler(console_handler)

    return root


def _send_email(subject: str, body: str, html_body: str | None = None) -> None:
    if not (config.SMTP_USER and config.SMTP_PASSWORD and config.NOTIFY_EMAIL_TO):
        return

    msg = EmailMessage()
    msg["From"] = config.SMTP_USER
    msg["To"] = config.NOTIFY_EMAIL_TO
    msg["Subject"] = subject
    msg.set_content(body)
    if html_body:
        msg.add_alternative(html_body, subtype="html")

    with smtplib.SMTP(config.SMTP_HOST, config.SMTP_PORT, timeout=20) as smtp:
        smtp.starttls(context=ssl.create_default_context())
        smtp.login(config.SMTP_USER, config.SMTP_PASSWORD)
        smtp.send_message(msg)
    logger.info("Sent summary email to %s", config.NOTIFY_EMAIL_TO)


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


def send_summary_notification(subject: str, body: str, html_body: str | None = None) -> None:
    """Dispatch configured Email and/or Telegram notifications without raising on failure."""
    try:
        _send_email(subject, body, html_body=html_body)
    except Exception as exc:
        logger.warning("Email notification failed: %s", exc)

    try:
        _send_telegram(subject, body)
    except Exception as exc:
        logger.warning("Telegram notification failed: %s", exc)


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
