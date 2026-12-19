"""Naukri profile refresher to keep profile activity timestamp recent."""

from __future__ import annotations

import logging

from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

import config
from core.browser import human_delay, is_login_page_url

logger = logging.getLogger(__name__)

SAVE_TIMEOUT_MS = 8_000


def refresh_profile(page: Page, *, dry_run: bool = False) -> bool:
    """Open the Naukri profile page and re-save resume headline to refresh rank.

    Returns True if refresh succeeded (or skipped safely in dry-run), False on failure.
    """
    logger.info("Navigating to Naukri profile for refresh: %s", config.NAUKRI_PROFILE_URL)
    page.goto(config.NAUKRI_PROFILE_URL, wait_until="domcontentloaded")
    human_delay(2.0, 3.5)

    if is_login_page_url(page.url):
        logger.error("Session expired during profile refresh (%s)", page.url)
        return False

    headline_edit_selectors = [
        "#lazyResumeHead span.edit",
        ".resumeHeadline span.edit",
        "[data-ga-track*='Resume Headline'] span.edit",
        "div:has(> span:text-is('Resume headline')) span.edit",
        "div:has(> span:text-is('Resume Headline')) .edit",
    ]

    edit_btn = None
    for selector in headline_edit_selectors:
        locator = page.locator(selector).first
        try:
            if locator.is_visible(timeout=2_500):
                edit_btn = locator
                break
        except Exception:
            continue

    if edit_btn is None:
        logger.warning("Could not locate Resume Headline edit button; skipping profile refresh.")
        return False

    if dry_run:
        logger.info("[DRY-RUN] Found Resume Headline edit button; skipping save click.")
        return True

    try:
        edit_btn.click()
        human_delay(1.5, 2.5)

        textarea = page.locator(
            "#resumeHeadlineTxt, textarea[name='resumeHeadline'], .resumeHeadlineEdit textarea"
        ).first
        textarea.wait_for(state="visible", timeout=8_000)

        current_text = textarea.input_value().strip()
        if not current_text:
            logger.warning("Resume headline textarea was empty; aborting edit without saving.")
            return False

        # Toggle a trailing period cleanly so Naukri registers a change and updates timestamp
        updated_text = current_text[:-1] if current_text.endswith(".") else f"{current_text}."
        textarea.fill(updated_text)
        human_delay(1.0, 2.0)

        # Narrow selector: exclude photo/unrelated Save buttons by scoping to the headline form
        save_btn = page.locator(
            "form[name='resumeHeadlineForm'] button[type='submit'], "
            ".resumeHeadlineEdit button:has-text('Save'), "
            "#resumeHeadlineTxt ~ button, "
            "button.saveG"
        ).first

        # If the specific form button isn't found, fall back but exclude obvious unrelated buttons
        if not save_btn.is_visible(timeout=2_000):
            save_btn = page.locator(
                "button[type='submit']:not(.save-photo):not([id*='photo']):visible"
            ).first

        save_btn.click()
        human_delay(2.0, 3.5)

        # Naukri closes the editor once it has saved. If it is still open, nothing was saved.
        try:
            textarea.wait_for(state="hidden", timeout=SAVE_TIMEOUT_MS)
        except PlaywrightTimeoutError:
            logger.warning("Naukri did not confirm that the headline was saved.")
            return False
        logger.info("Profile resume headline refreshed successfully.")
        return True
    except Exception as exc:
        logger.warning("Profile refresh failed non-fatally: %s", exc)
        return False
