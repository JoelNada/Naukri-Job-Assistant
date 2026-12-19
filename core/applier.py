"""Naukri job application executor handling instant-apply and questionnaire drawers."""

from __future__ import annotations

import logging
import json
import re
from typing import Callable
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Locator, Page

from core.ai import AiLimitError
from core.browser import (
    SessionExpiredError,
    SiteBlockedError,
    human_delay,
    is_access_denied,
    is_login_page_url,
    is_naukri_url,
)
from core.form_filler import (
    DEFAULT_DISALLOWED_PROMPTS as DISALLOWED_PROMPTS,
    close_container_safely,
    extract_question_from_container,
    fill_question_answer as _fill_drawer_answer,
    is_page_closed_error,
    safe_click as _safe_click,
    wait_visible,
)
from core.portals.base import ApplyOutcome, JobListing, is_external_apply_label
from core.questionnaire import QuestionItem, QuestionnaireSolver
from core.resume_matcher import extract_job_description_from_page
from core.stopping import RunStopped, check_stop

logger = logging.getLogger(__name__)

# Consecutive refused pages that mean Naukri is blocking the run, not just one restricted job.
BLOCKED_STREAK_LIMIT = 2
BLOCKED_RUN_MESSAGE = "Naukri is refusing access, so the run was stopped. Wait a while before trying again."

# Places that list other jobs, whose "Applied" labels say nothing about this one.
_OTHER_JOBS = "aside *, article *, li *, [data-job-id] *, [class*='similar' i] *, [class*='recommend' i] *, .chatbot_Drawer *"

_NAUKRI_PROMPT_SELECTOR = ".botMsg .msg, .botItem .botMsg, .botItem .msg, .question, legend, .qs-label, p.msg"
_NAUKRI_CLOSE_SELECTORS = (
    "button.crossIcon",
    ".crossIcon",
    "button[aria-label='Close']",
    "button:has-text('Cancel')",
    "button:has-text('Close')",
)


def _find_apply_button(page: Page) -> tuple[Locator | None, str]:
    """Locate the primary Apply / Company Site / Already Applied button on a job page."""
    # This job's own button comes first: "Applied" may also label other jobs listed on the page.
    primary = page.locator("button#apply-button, button.apply-button").first
    try:
        primary.wait_for(state="visible", timeout=2_000)
        return primary, (primary.inner_text() or "").strip()
    except Exception as exc:
        logger.debug("No primary apply button, trying other layouts: %s", exc)

    selectors = [
        f"button:not({_OTHER_JOBS}):has-text('Apply on company site')",
        f"a:not({_OTHER_JOBS}):has-text('Apply on company site')",
        f"button:not({_OTHER_JOBS}):has-text('Apply')",
    ]
    for selector in selectors:
        loc = page.locator(selector).first
        try:
            if wait_visible(loc, timeout=2_000):
                return loc, (loc.inner_text() or "").strip()
        except Exception:
            continue

    already_applied = page.locator(
        f":is(span, button, #already-applied):not({_OTHER_JOBS})"
    ).filter(has_text=_APPLIED_LABEL).first
    try:
        if wait_visible(already_applied, timeout=1_500):
            txt = (already_applied.inner_text() or "").strip()
            if _APPLIED_LABEL.match(txt):
                return already_applied, txt
    except Exception:
        pass

    return None, ""


# Complete statements only. Questions such as "Have you applied here before?" must never match.
_SUCCESS_TEXT = re.compile(
    r"^\s*(?:(?:you have |you've )?(?:successfully applied|applied successfully)"
    r"|(?:your )?application (?:has been |was )?(?:successfully )?(?:submitted|sent))\b[^?]*$",
    re.IGNORECASE,
)
_APPLIED_LABEL = re.compile(r"^\s*applied\s*$", re.IGNORECASE)


def _is_save_apply_success(url: str, job_id: str) -> bool:
    """Return True if a Naukri saveApply address reports success for this job."""
    parts = urlsplit(url or "")
    if "saveapply" not in parts.path.lower():
        return False
    query = {k.lower(): v[0] for k, v in parse_qs(parts.query).items()}
    if "multiapplyresp" not in query:
        return True
    try:
        result = json.loads(query["multiapplyresp"])
        return str(result.get(job_id)) == "200"
    except (ValueError, AttributeError):
        return False


def _confirmation_signals(page: Page) -> set[str]:
    """Return which on-page signs of a submitted application are currently visible."""
    candidates = {
        "message": page.get_by_text(_SUCCESS_TEXT),
        "button": page.locator(f"button:not({_OTHER_JOBS})").filter(has_text=_APPLIED_LABEL),
        "label": page.locator(f"span:not({_OTHER_JOBS})").filter(has_text=_APPLIED_LABEL),
        "marker": page.locator(f":is(#already-applied, .already-applied, span.applied-date, .apply-success):not({_OTHER_JOBS})"),
    }
    found: set[str] = set()
    for name, locator in candidates.items():
        try:
            if locator.locator("visible=true").count() > 0:
                found.add(name)
        except Exception as exc:
            # The page may be navigating; a later check will look again.
            logger.debug("Could not check confirmation signal '%s': %s", name, exc)
    return found


def _extract_current_drawer_question(drawer: Locator) -> tuple[QuestionItem | None, Locator | None]:
    """Extract the active unanswered question and its input container from a Naukri chatbot/modal."""
    return extract_question_from_container(
        drawer,
        _NAUKRI_PROMPT_SELECTOR,
        disallowed_prompts=DISALLOWED_PROMPTS,
    )


def _close_drawer_safely(page: Page, drawer: Locator) -> None:
    """Close an open questionnaire drawer without submitting."""
    close_container_safely(page, drawer, _NAUKRI_CLOSE_SELECTORS)


def _find_questionnaire_drawer(page: Page) -> Locator | None:
    """Return the active questionnaire drawer/modal, ignoring unrelated cookie/promo dialogs."""
    specific = page.locator(".chatbot_Drawer, [class*='chatbot_Drawer'], .apply-questionnaire-modal").first
    try:
        if wait_visible(specific, timeout=4_000):
            return specific
    except Exception:
        pass
    dialog = page.locator("div[role='dialog']:visible").first
    try:
        if dialog.count() > 0 and wait_visible(dialog, timeout=500):
            has_form = dialog.locator(f"input, textarea, select, {_NAUKRI_PROMPT_SELECTOR}").count() > 0
            if has_form:
                return dialog
    except Exception:
        pass
    return None


def _open_job(page: Page, job: JobListing) -> tuple[ApplyOutcome | None, Locator | None, str]:
    """Open a job and find its Apply button. The outcome is set when there is nothing to apply to here."""
    logger.info("Opening job %s: %s @ %s", job.job_id, job.title, job.company)
    status_code: int | None = None
    try:
        resp = page.goto(job.url, wait_until="commit", timeout=20_000)
        status_code = resp.status if resp else None
    except Exception as nav_err:
        err_msg = str(nav_err)
        if "ERR_ABORTED" not in err_msg and "net::" not in err_msg:
            raise
        human_delay(1.5, 2.5)
        if not is_login_page_url(page.url) and not is_naukri_url(page.url):
            return ApplyOutcome("failed", f"Navigation aborted and landed off-Naukri: {page.url}"), None, ""
    human_delay(2.0, 3.5)

    if not is_naukri_url(page.url):
        return ApplyOutcome("skipped_external", f"Redirected off Naukri: {page.url}"), None, ""

    if is_login_page_url(page.url):
        raise SessionExpiredError("Naukri logged you out. Log in again to continue.")

    if is_access_denied(page, status_code):
        logger.warning("Naukri refused access to job %s.", job.job_id)
        return ApplyOutcome("blocked", "Naukri refused access to this page"), None, ""

    btn, btn_text = _find_apply_button(page)
    if btn is None:
        if _confirmation_signals(page):
            return ApplyOutcome("already_applied_on_site", "Already applied"), None, ""
        return ApplyOutcome("failed", "Apply button not found"), None, ""

    if re.search(r"\b(login|log in|register|sign in)\b", btn_text, re.IGNORECASE):
        raise SessionExpiredError("Naukri is asking you to log in before applying.")

    if _APPLIED_LABEL.match(btn_text.strip()):
        return ApplyOutcome("already_applied_on_site", "Button indicates already applied"), None, ""

    if is_external_apply_label(btn_text):
        logger.info("Skipping external job %s (%s)", job.job_id, btn_text)
        return ApplyOutcome("skipped_external", btn_text), None, ""

    return None, btn, btn_text


def _read_description(page: Page) -> str:
    try:
        return extract_job_description_from_page(page)
    except Exception as exc:
        logger.debug("Could not read the job description: %s", exc)
        return ""


def _tolerate_page_errors(job: JobListing, action: Callable[[], ApplyOutcome], page: Page | None = None) -> ApplyOutcome:
    """Turn per-job errors into a failed outcome; problems that affect the whole run propagate."""
    try:
        return action()
    except (SessionExpiredError, SiteBlockedError):
        raise
    except Exception as exc:
        check_stop()  # Stop closes the page, which looks like a page error
        if is_page_closed_error(exc, page):
            raise
        logger.warning("Unhandled exception on job %s (%s @ %s): %s", job.job_id, job.title, job.company, exc)
        return ApplyOutcome(status="failed", reason=str(exc)[:200])


def check_job(page: Page, job: JobListing) -> ApplyOutcome:
    """Read a job without clicking anything. Status "ready" means it can be applied to on Naukri."""

    def check() -> ApplyOutcome:
        early, _btn, btn_text = _open_job(page, job)
        return early or ApplyOutcome("ready", f"Direct Apply verified ({btn_text})", description=_read_description(page))

    return _tolerate_page_errors(job, check, page)


def apply_to_job(
    page: Page,
    job: JobListing,
    solver: QuestionnaireSolver,
    *,
    dry_run: bool = False,
    match_score: int | None = None,
    on_submit: Callable[[], None] = lambda: None,
) -> ApplyOutcome:
    """Open a job listing, skip external applications, and submit internal Naukri applies.

    `match_score` is the resume match already worked out for this job, kept with its result.
    `on_submit` runs just before the click that can send an application. If it fails, nothing is clicked.
    """
    # Listen for Naukri's application submission response (/myapply/saveApply)
    applied_network = {"applied": False}
    signals_before: set[str] = set()
    clicked_apply = False
    job_description = ""

    def _on_response(response):
        if response.status == 200 and _is_save_apply_success(response.url, job.job_id):
            applied_network["applied"] = True

    page.on("response", _on_response)

    def is_confirmed_applied() -> bool:
        # Only signs that appeared after clicking Apply count as proof.
        return (
            applied_network["applied"]
            or _is_save_apply_success(page.url, job.job_id)
            or bool(_confirmation_signals(page) - signals_before)
        )

    def settle_and_return(status: str, reason: str) -> ApplyOutcome:
        try:
            page.remove_listener("response", _on_response)
        except Exception:
            pass
        if status == "applied":
            try:
                page.wait_for_load_state("domcontentloaded", timeout=4_000)
            except Exception:
                pass
        if match_score is not None:
            reason = f"[{match_score}% Match] {reason}".strip()
        return ApplyOutcome(status=status, reason=reason, match_score=match_score, description=job_description)

    try:
        early, btn, btn_text = _open_job(page, job)
        if early or btn is None:
            return settle_and_return(early.status, early.reason) if early else settle_and_return("failed", "Apply button not found")
        job_description = _read_description(page)

        if dry_run:
            logger.info("[DRY-RUN] Verified Direct Apply button ('%s') for job %s; not clicking final submit.", btn_text, job.job_id)
            return settle_and_return("dry_run", f"Direct Apply verified ({btn_text})")

        signals_before = _confirmation_signals(page)
        check_stop()
        on_submit()
        clicked_apply = True
        _safe_click(btn)
        human_delay(2.0, 3.5)

        # Check if redirected away from Naukri immediately after click
        if not is_naukri_url(page.url):
            return settle_and_return("skipped_external", f"Redirected to external URL: {page.url}")

        if is_confirmed_applied():
            return settle_and_return("applied", "Instant apply succeeded")

        # Handle intermediate Naukri questionnaire drawer/modal if it appeared
        drawer = _find_questionnaire_drawer(page)
        if drawer is None:
            if is_confirmed_applied():
                return settle_and_return("applied", "Instant apply succeeded")
            return settle_and_return("unconfirmed", "Clicked Apply but saw no confirmation")

        # Iterate through questionnaire steps (up to 15 questions max safety limit)
        last_question_sig: tuple[str, str, tuple[str, ...]] | None = None
        for step in range(15):
            if is_confirmed_applied():
                return settle_and_return("applied", f"Submitted after {step} question(s)")

            question, target = _extract_current_drawer_question(drawer)
            if question is None or target is None:
                # Check if a final Save/Submit button is waiting
                submit_btn = drawer.locator("button:has-text('Submit'), button:has-text('Save'), div.sendMsg, .sendMsgbtn_container").first
                if submit_btn.count() > 0 and submit_btn.is_visible(timeout=1_000):
                    _safe_click(submit_btn)
                    human_delay(2.0, 3.5)

                for _ in range(3):
                    if is_confirmed_applied():
                        return settle_and_return("applied", f"Submitted after {step} question(s)")
                    human_delay(1.0, 1.5)
                break

            question_sig = (question.prompt, question.input_type, tuple(question.options))
            if question_sig == last_question_sig:
                logger.warning("Questionnaire stuck on repeated prompt for job %s: '%s'", job.job_id, question.prompt)
                break
            last_question_sig = question_sig

            try:
                resolution = solver.solve(question)
            except AiLimitError as exc:
                _close_drawer_safely(page, drawer)
                return settle_and_return("ai_limit", f"{exc}: could not answer '{question.prompt[:80]}'. Apply yourself from Action required.")
            if resolution.answer is None:
                logger.warning(
                    "Safe skip on job %s due to unknown mandatory question: '%s'",
                    job.job_id,
                    question.prompt,
                )
                _close_drawer_safely(page, drawer)
                return settle_and_return(
                    "skipped_unknown_question",
                    f"Unknown question: {question.prompt}",
                )

            logger.info(
                "Answered '%s' -> '%s' (source=%s, confidence=%.1f)",
                question.prompt,
                resolution.answer,
                resolution.source,
                resolution.confidence,
            )
            if not _fill_drawer_answer(drawer, question, target, resolution.answer):
                _close_drawer_safely(page, drawer)
                return settle_and_return("failed", f"Failed to fill input for: {question.prompt}")

            human_delay(1.0, 2.0)
            next_btn = drawer.locator(
                "div.sendMsg, button:has-text('Save'), button:has-text('Next'), button:has-text('Submit'), .sendMsgbtn_container"
            ).first
            if next_btn.count() > 0 and wait_visible(next_btn, timeout=1_500):
                _safe_click(next_btn)
            else:
                try:
                    target.press("Enter")
                except Exception:
                    page.keyboard.press("Enter")
            human_delay(1.5, 2.5)

            if is_confirmed_applied():
                return settle_and_return("applied", f"Submitted after {step + 1} question(s)")

        for _ in range(3):
            if is_confirmed_applied():
                return settle_and_return("applied", "Questionnaire completed")
            human_delay(1.0, 1.5)

        _close_drawer_safely(page, drawer)
        return settle_and_return("unconfirmed", "Answered the questionnaire but saw no confirmation")
    except (Exception, RunStopped) as exc:
        if not clicked_apply:
            try:
                page.remove_listener("response", _on_response)
            except Exception:
                pass
            raise
        if isinstance(exc, RunStopped):
            # The click cannot be taken back, so give Naukri a moment to say whether it counted.
            for _ in range(5):
                if is_confirmed_applied():
                    return settle_and_return("applied", "Applied just before you pressed Stop")
                try:
                    page.wait_for_timeout(250)
                except Exception:
                    break
            return settle_and_return("unconfirmed", "Stopped before Naukri confirmed it")
        logger.warning("Error after clicking Apply on job %s: %s", job.job_id, exc)
        return settle_and_return("unconfirmed", f"Error after clicking Apply: {str(exc)[:150]}")


def safe_apply_to_job(
    page: Page,
    job: JobListing,
    solver: QuestionnaireSolver,
    *,
    dry_run: bool = False,
    match_score: int | None = None,
    on_submit: Callable[[], None] = lambda: None,
) -> ApplyOutcome:
    """Apply to a job, turning errors that concern only this job into a failed outcome."""
    return _tolerate_page_errors(
        job, lambda: apply_to_job(page, job, solver, dry_run=dry_run, match_score=match_score, on_submit=on_submit), page
    )
