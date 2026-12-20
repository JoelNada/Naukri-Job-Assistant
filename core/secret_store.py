"""Keeps API keys and passwords in the OS credential store (Windows Credential Manager)."""

from __future__ import annotations

import logging

import keyring

logger = logging.getLogger(__name__)

SERVICE_NAME = "NaukriJobAssistant"
# Secrets the Settings page can save. The Gmail sign-in token is kept by core/gmail.py and never passes
# through the interface.
SECRET_KEYS = ("gemini_api_key",)
GMAIL_TOKEN_KEY = "gmail_refresh_token"


def get_secret(name: str) -> str:
    """Return a stored secret, or an empty string when missing or the store is unavailable."""
    try:
        return keyring.get_password(SERVICE_NAME, name) or ""
    except Exception as exc:
        logger.warning("Could not read '%s' from the credential store: %s", name, type(exc).__name__)
        return ""


def set_secret(name: str, value: str) -> bool:
    """Store a secret (an empty value deletes it). Returns True only once it is confirmed."""
    try:
        if value:
            keyring.set_password(SERVICE_NAME, name, value)
        elif keyring.get_password(SERVICE_NAME, name) is not None:
            keyring.delete_password(SERVICE_NAME, name)
        return (keyring.get_password(SERVICE_NAME, name) or "") == value
    except Exception as exc:
        logger.error("Could not save '%s' to the credential store: %s", name, type(exc).__name__)
        return False
