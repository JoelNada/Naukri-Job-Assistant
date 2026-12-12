"""Naukri job application executor handling instant-apply and questionnaire drawers."""

from __future__ import annotations

import logging
import json
import re
from dataclasses import dataclass
from typing import Callable
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import Locator, Page

import config
from core.browser import (
    SessionExpiredError,
    SiteBlockedError,
    human_delay,
    is_access_denied,
    is_login_page_url,
)
from core.job_scraper import JobListing, is_external_apply_label
from core.questionnaire import AiLimitError, QuestionItem, QuestionnaireSolver
from core.stopping import RunStopped, check_stop
from core.resume_matcher import extract_job_description_from_page, score_resume_job_match

logger = logging.getLogger(__name__)

# Consecutive refused pages that mean Naukri is blocking the run, not just one restricted job.
BLOCKED_STREAK_LIMIT = 2
BLOCKED_RUN_MESSAGE = "Naukri is refusing access, so the run was stopped. Wait a while before trying again."


@dataclass(frozen=True)
class ApplyOutcome:
    """Result of attempting to apply to a single Naukri job."""

    status: str  # "applied", "dry_run", "skipped_external", "skipped_low_match", "skipped_unknown_question",
    # "already_applied_on_site", "unconfirmed" (clicked, but no proof it was submitted), "blocked", "failed",
    # "ai_limit" (the user's AI key hit its limit, so the user must apply themselves)
    reason: str = ""
    match_score: int | None = None
    description: str = ""  # key skills and job description, kept for interview preparation


def _is_naukri_url(url: str) -> bool:
    host = (urlsplit(url or "").hostname or "").lower()
    return host == "naukri.com" or host.endswith(".naukri.com")


def _find_apply_button(page: Page) -> tuple[Locator | None, str]:
    """Locate the primary Apply / Company Site / Already Applied button on a job page."""
    # This job's own button comes first: "Applied" may also label other jobs listed on the page.
    primary = page.locator("button#apply-button, button.apply-button").first
    try:
        primary.wait_for(state="visible", timeout=2_000)
        return primary, (primary.inner_text() or "").strip()
    except Exception as exc:
        logger.debug("No primary apply button, trying other layouts: %s", exc)

    already_applied = page.locator(
        "span:has-text('Applied'), button:has-text('Applied'), #already-applied"
    ).first
    try:
        if already_applied.is_visible(timeout=1_500):
            txt = (already_applied.inner_text() or "").strip()
            if txt.lower() == "applied":
                return already_applied, txt
    except Exception:
        pass

    selectors = [
        "button:has-text('Apply on company site')",
        "button:has-text('Apply')",
        "a:has-text('Apply on company site')",
    ]
    for selector in selectors:
        loc = page.locator(selector).first
        try:
            if loc.is_visible(timeout=2_000):
                return loc, (loc.inner_text() or "").strip()
        except Exception:
            continue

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


# Places that list other jobs, whose "Applied" labels say nothing about this one.
_OTHER_JOBS = "aside *, article *, li *, [data-job-id] *, [class*='similar' i] *, [class*='recommend' i] *, .chatbot_Drawer *"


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


DISALLOWED_PROMPTS = {
    "yes", "no", "save", "next", "submit", "skip", "continue", "cancel", "apply", "applied"
}


def _extract_current_drawer_question(drawer: Locator) -> tuple[QuestionItem | None, Locator | None]:
    """Extract the active unanswered question and its input container from a Naukri chatbot/modal."""
    # Naukri chatbot messages place the bot prompt in bot message containers.
    # Note: <label> is deliberately excluded so option labels (e.g. 'Yes'/'No') are never mistaken for questions.
    prompt_candidates = drawer.locator(
        ".botMsg .msg, .botItem .botMsg, .botItem .msg, .question, legend, .qs-label, p.msg"
    )
    prompt_text = ""
    count = prompt_candidates.count()
    for idx in range(count - 1, -1, -1):
        try:
            txt = (prompt_candidates.nth(idx).inner_text() or "").strip()
            if txt and len(txt) > 3 and txt.lower() not in DISALLOWED_PROMPTS:
                prompt_text = txt
                break
        except Exception:
            continue

    if not prompt_text:
        return None, None

    # Inspect active input area inside the drawer/footer.
    # 1. Radio buttons (including custom-styled hidden radio inputs with visible labels)
    radio_options = _extract_choice_labels(drawer, "radio")
    if radio_options:
        return QuestionItem(prompt=prompt_text, input_type="radio", options=radio_options), drawer

    # 2. Dropdown <select>
    select_el = drawer.locator("select:visible").first
    if select_el.count() > 0:
        options = [
            (opt.inner_text() or "").strip()
            for opt in select_el.locator("option").all()
            if (opt.inner_text() or "").strip() and "select" not in (opt.inner_text() or "").strip().lower()
        ]
        return QuestionItem(prompt=prompt_text, input_type="select", options=options), select_el

    # 3. Checkboxes (including custom-styled hidden checkbox inputs with visible labels)
    checkbox_options = _extract_choice_labels(drawer, "checkbox")
    if checkbox_options:
        return QuestionItem(prompt=prompt_text, input_type="checkbox", options=checkbox_options), drawer

    # 4. Textarea
    textarea_el = drawer.locator("textarea:visible").first
    if textarea_el.count() > 0:
        return QuestionItem(prompt=prompt_text, input_type="textarea"), textarea_el

    # 5. Text / number / contenteditable inputs (MUST be checked BEFORE hidden file inputs!)
    text_input = drawer.locator(
        "input[type='text']:visible, input[type='number']:visible, "
        "input:not([type]):visible, div[contenteditable='true']:visible"
    ).first
    if text_input.count() > 0:
        input_type_attr = (text_input.get_attribute("type") or "text").lower()
        return QuestionItem(
            prompt=prompt_text,
            input_type="number" if input_type_attr == "number" else "text",
        ), text_input

    # 6. File upload — only when no text/choice input is active AND prompt/visible control asks for a file
    file_input = drawer.locator("input[type='file']").first
    if file_input.count() > 0:
        prompt_lower = prompt_text.lower()
        is_file_prompt = any(
            kw in prompt_lower for kw in ("upload", "attach", "resume", "cv", "document", "file")
        )
        if file_input.is_visible() or is_file_prompt:
            return QuestionItem(prompt=prompt_text, input_type="file"), file_input

    return None, None


def _get_choice_label_element_and_text(container: Locator, inp: Locator) -> tuple[Locator | None, str]:
    """Find the visible label element and text associated with a radio/checkbox input."""
    try:
        inp_id = inp.get_attribute("id")
        if inp_id:
            lbl = container.locator(f"label[for='{inp_id}']").first
            if lbl.count() > 0 and lbl.is_visible():
                txt = (lbl.inner_text() or "").strip()
                if txt:
                    return lbl, txt
        parent_lbl = inp.locator("xpath=ancestor::label[1]")
        if parent_lbl.count() > 0 and parent_lbl.is_visible():
            txt = (parent_lbl.inner_text() or "").strip()
            if txt:
                return parent_lbl, txt
        sibling_lbl = inp.locator("xpath=following-sibling::label[1]")
        if sibling_lbl.count() > 0 and sibling_lbl.is_visible():
            txt = (sibling_lbl.inner_text() or "").strip()
            if txt:
                return sibling_lbl, txt
        if inp.is_visible():
            val = (inp.get_attribute("value") or "").strip()
            if val:
                return inp, val
    except Exception:
        pass
    return None, ""


def _extract_choice_labels(container: Locator, input_type: str) -> list[str]:
    """Read visible option labels associated with radio or checkbox inputs."""
    labels: list[str] = []
    inputs = container.locator(f"input[type='{input_type}']")
    for idx in range(inputs.count()):
        inp = inputs.nth(idx)
        _el, label_text = _get_choice_label_element_and_text(container, inp)
        if label_text and label_text not in labels:
            labels.append(label_text)
    return labels


def _select_single_choice(drawer: Locator, input_type: str, target_answer: str) -> bool:
    """Click/check a single radio or checkbox matching target_answer."""
    norm_target = target_answer.strip().lower()
    inputs = drawer.locator(f"input[type='{input_type}']")

    # Exact matches only: 'No' must never select 'Not sure'.
    for idx in range(inputs.count()):
        inp = inputs.nth(idx)
        click_el, label_text = _get_choice_label_element_and_text(drawer, inp)
        val = (inp.get_attribute("value") or "").strip().lower()
        if label_text.lower() == norm_target or val == norm_target:
            if click_el is not None:
                try:
                    click_el.click()
                    return True
                except Exception:
                    pass
            try:
                inp.check(force=True)
                return True
            except Exception:
                pass

    return False


def _fill_drawer_answer(drawer: Locator, question: QuestionItem, target: Locator, answer: str) -> bool:
    """Apply the resolved answer into the active questionnaire input widget."""
    try:
        if question.input_type == "radio":
            return _select_single_choice(drawer, "radio", answer)

        if question.input_type == "checkbox":
            # Support single or comma/semicolon-separated multi-select answers
            parts = [p.strip() for p in answer.replace(";", ",").split(",") if p.strip()]
            if not parts:
                return False
            # Every part must be ticked: half of an answer is a different answer.
            return all([_select_single_choice(drawer, "checkbox", part) for part in parts])

        if question.input_type == "select":
            target.select_option(label=answer)
            return True

        if question.input_type == "file":
            later_btn = drawer.locator(
                "button, a, [role='button'], span, div, p, label"
            ).filter(
                has_text=re.compile(
                    r"(?:i['’]?ll\s*do\s*(?:it\s*)?later|upload\s*later|do\s*it\s*later)",
                    re.IGNORECASE,
                )
            ).last
            if later_btn.count() > 0:
                _safe_click(later_btn)
                logger.info("Clicked 'I'll do it later' / 'Upload later' for resume prompt.")
                human_delay(1.0, 1.8)
                return True

            resume_path = config.RESUME_PATH
            if resume_path and resume_path.exists():
                try:
                    target.set_input_files(str(resume_path))
                except Exception:
                    drawer.locator("input[type='file']").first.set_input_files(str(resume_path))
                logger.info("Uploaded resume file: %s", resume_path)
                human_delay(2.5, 3.5)
                return True
            logger.warning("Resume file not found at %s and no 'Upload later' button found.", config.RESUME_PATH)
            return False

        tag_name = target.evaluate("el => el.tagName.toLowerCase()")
        if tag_name in ("input", "textarea"):
            target.fill(answer)
        else:
            target.click()
            target.fill(answer)
        return True
    except Exception as exc:
        logger.warning("Failed to fill answer '%s' for '%s': %s", answer, question.prompt, exc)
        return False


def _safe_click(locator: Locator) -> None:
    """Click an element cleanly using force=True, falling back to native DOM evaluate click."""
    try:
        locator.click(force=True, timeout=1_500)
        return
    except Exception:
        pass
    try:
        locator.evaluate("el => el.click()")
        return
    except Exception:
        pass
    try:
        locator.dispatch_event("click")
    except Exception:
        pass


def _close_drawer_safely(page: Page, drawer: Locator) -> None:
    """Close an open questionnaire drawer without submitting."""
    close_selectors = [
        "button.crossIcon",
        ".crossIcon",
        "button[aria-label='Close']",
        "button:has-text('Cancel')",
        "button:has-text('Close')",
    ]
    for sel in close_selectors:
        btn = drawer.locator(sel).first
        try:
            if btn.is_visible(timeout=1_000):
                _safe_click(btn)
                return
        except Exception:
            continue
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass


def apply_to_job(
    page: Page,
    job: JobListing,
    solver: QuestionnaireSolver,
    *,
    dry_run: bool = False,
    resume_text: str = "",
    match_filter_enabled: bool = False,
    match_threshold: int = 65,
    on_submit: Callable[[], None] = lambda: None,
) -> ApplyOutcome:
    """Open a job listing, skip external applications, and submit internal Naukri applies.

    `on_submit` runs just before the click that can send an application. If it fails, nothing is clicked.
    """
    logger.info("Opening job %s: %s @ %s", job.job_id, job.title, job.company)

    # Listen for Naukri's application submission response (/myapply/saveApply)
    applied_network = {"applied": False}
    current_match_score: int | None = None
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
        if current_match_score is not None and f"{current_match_score}%" not in reason:
            reason = f"[{current_match_score}% Match] {reason}".strip()
        return ApplyOutcome(status=status, reason=reason, match_score=current_match_score, description=job_description)

    def ai_limit(exc: AiLimitError, what: str) -> ApplyOutcome:
        try:
            solver.limit_hit = str(exc)
        except AttributeError:
            pass
        return settle_and_return("ai_limit", f"{exc}: could not {what}. Apply yourself from Action required.")

    try:
        status_code: int | None = None
        try:
            resp = page.goto(job.url, wait_until="commit", timeout=20_000)
            status_code = resp.status if resp else None
        except Exception as nav_err:
            err_msg = str(nav_err)
            if "ERR_ABORTED" not in err_msg and "net::" not in err_msg:
                raise
            human_delay(1.5, 2.5)
            if not is_login_page_url(page.url) and not _is_naukri_url(page.url):
                return settle_and_return("failed", f"Navigation aborted and landed off-Naukri: {page.url}")
        human_delay(2.0, 3.5)

        if is_login_page_url(page.url):
            raise SessionExpiredError("Naukri logged you out. Log in again to continue.")

        if is_access_denied(page, status_code):
            logger.warning("Naukri refused access to job %s.", job.job_id)
            return settle_and_return("blocked", "Naukri refused access to this page")

        btn, btn_text = _find_apply_button(page)
        if btn is None:
            if _confirmation_signals(page):
                return settle_and_return("already_applied_on_site", "Already applied")
            return settle_and_return("failed", "Apply button not found")

        if re.search(r"\b(login|log in|register|sign in)\b", btn_text, re.IGNORECASE):
            raise SessionExpiredError("Naukri is asking you to log in before applying.")

        if btn_text.strip().lower() == "applied":
            return settle_and_return("already_applied_on_site", "Button indicates already applied")

        if is_external_apply_label(btn_text):
            logger.info("Skipping external job %s (%s)", job.job_id, btn_text)
            return settle_and_return("skipped_external", btn_text)

        try:
            job_description = extract_job_description_from_page(page)
        except Exception as exc:
            logger.debug("Could not read the job description: %s", exc)

        if match_filter_enabled and resume_text.strip():
            limit = getattr(solver, "limit_hit", "")
            if isinstance(limit, str) and limit:
                return ai_limit(AiLimitError(limit), "score the resume match")
            try:
                score, match_reason = score_resume_job_match(
                    resume_text=resume_text,
                    job_title=job.title,
                    job_company=job.company,
                    job_description=job_description,
                )
            except AiLimitError as exc:
                return ai_limit(exc, "score the resume match")
            current_match_score = score
            if score < match_threshold:
                logger.info(
                    "Skipping job %s (%s @ %s): %d%% match < %d%% (%s)",
                    job.job_id,
                    job.title,
                    job.company,
                    score,
                    match_threshold,
                    match_reason,
                )
                return settle_and_return(
                    "skipped_low_match",
                    f"{score}% match (< {match_threshold}%) — {match_reason}",
                )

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
        if not _is_naukri_url(page.url):
            return settle_and_return("skipped_external", f"Redirected to external URL: {page.url}")

        if is_confirmed_applied():
            return settle_and_return("applied", "Instant apply succeeded")

        # Handle intermediate Naukri questionnaire drawer/modal if it appeared
        drawer = page.locator(".chatbot_Drawer, [class*='chatbot_Drawer'], .apply-questionnaire-modal, div[role='dialog']").first
        try:
            if not drawer.is_visible(timeout=4_000):
                if is_confirmed_applied():
                    return settle_and_return("applied", "Instant apply succeeded")
                return settle_and_return("unconfirmed", "Clicked Apply but saw no confirmation")
        except Exception:
            return settle_and_return("unconfirmed", "Clicked Apply but saw no confirmation")

        # Iterate through questionnaire steps (up to 15 questions max safety limit)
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

            try:
                resolution = solver.solve(question)
            except AiLimitError as exc:
                _close_drawer_safely(page, drawer)
                return ai_limit(exc, f"answer '{question.prompt[:80]}'")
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
            if next_btn.count() > 0 and next_btn.is_visible(timeout=1_500):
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
            page.remove_listener("response", _on_response)
            raise
        if isinstance(exc, RunStopped):
            # The click cannot be taken back, so give Naukri a moment to say whether it counted.
            for _ in range(5):
                if is_confirmed_applied():
                    return settle_and_return("applied", "Applied just before you pressed Stop")
                page.wait_for_timeout(250)
            return settle_and_return("unconfirmed", "Stopped before Naukri confirmed it")
        logger.warning("Error after clicking Apply on job %s: %s", job.job_id, exc)
        return settle_and_return("unconfirmed", f"Error after clicking Apply: {str(exc)[:150]}")


def safe_apply_to_job(
    page: Page,
    job: "JobListing",
    solver: QuestionnaireSolver,
    *,
    dry_run: bool = False,
    resume_text: str = "",
    match_filter_enabled: bool = False,
    match_threshold: int = 65,
    on_submit: Callable[[], None] = lambda: None,
) -> ApplyOutcome:
    """Turn per-job errors into a failed outcome; problems that affect the whole run propagate."""
    try:
        return apply_to_job(
            page,
            job,
            solver,
            dry_run=dry_run,
            resume_text=resume_text,
            match_filter_enabled=match_filter_enabled,
            match_threshold=match_threshold,
            on_submit=on_submit,
        )
    except (SessionExpiredError, SiteBlockedError):
        raise
    except Exception as exc:
        check_stop()  # Stop closes the page, which looks like a page error
        logger.warning("Unhandled exception on job %s (%s @ %s): %s", job.job_id, job.title, job.company, exc)
        return ApplyOutcome(status="failed", reason=str(exc)[:200])
