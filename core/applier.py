"""Naukri job application executor handling instant-apply and questionnaire drawers."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass

from playwright.sync_api import Locator, Page

import config
from core.browser import human_delay, is_login_page_url
from core.job_scraper import JobListing, is_external_apply_label
from core.questionnaire import QuestionItem, QuestionnaireSolver
from core.resume_matcher import extract_job_description_from_page, score_resume_job_match

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ApplyOutcome:
    """Result of attempting to apply to a single Naukri job."""

    status: str  # "applied", "dry_run", "skipped_external", "skipped_low_match", "skipped_unknown_question", "already_applied_on_site", "failed"
    reason: str = ""
    match_score: int | None = None


def _find_apply_button(page: Page) -> tuple[Locator | None, str]:
    """Locate the primary Apply / Company Site / Already Applied button on a job page."""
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
        "button#apply-button",
        "button.apply-button",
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


def _has_applied_confirmation(page: Page) -> bool:
    """Check whether Naukri shows a confirmation message or URL indicating application success."""
    current_url = (page.url or "").lower()
    if "saveapply" in current_url or "multiapplyresp" in current_url:
        return True
    if "/myapply/" in current_url and ("applied" in current_url or "success" in current_url):
        return True

    confirmation_selectors = [
        "text=/applied successfully/i",
        "text=/you have successfully applied/i",
        "text=/application (has been )?submitted/i",
        "text=/application (has been )?sent/i",
        "text=/successfully applied/i",
        "span.applied-date",
        "#already-applied",
        ".already-applied",
        ".apply-message:has-text('Applied')",
        ".chatbot_Drawer:has-text('successfully applied')",
        ".chatbot_Drawer:has-text('Application submitted')",
        ".chatbot_Drawer:has-text('Applied')",
        "button.apply-button:has-text('Applied')",
        "button:has-text('Applied')",
        ".apply-success",
        ".success-msg",
        "div:has-text('Application sent')",
    ]
    for selector in confirmation_selectors:
        try:
            loc = page.locator(selector).first
            if loc.count() > 0 and loc.is_visible(timeout=500):
                return True
        except Exception:
            continue
    return False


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

    # Pass 1: exact normalized label or value match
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

    # Pass 2: substring match on visible label
    for idx in range(inputs.count()):
        inp = inputs.nth(idx)
        click_el, label_text = _get_choice_label_element_and_text(drawer, inp)
        if label_text and (norm_target in label_text.lower() or label_text.lower() in norm_target):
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
            any_selected = False
            for part in parts:
                if _select_single_choice(drawer, "checkbox", part):
                    any_selected = True
            return any_selected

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
) -> ApplyOutcome:
    """Open a job listing, skip external applications, and submit internal Naukri applies."""
    logger.info("Opening job %s: %s @ %s", job.job_id, job.title, job.company)

    # Listen for Naukri's background application submission API calls (/myapply/saveApply)
    applied_network = {"applied": False}
    current_match_score: int | None = None

    def _on_response(response):
        try:
            url_lower = response.url.lower()
            if "saveapply" in url_lower:
                if response.status == 200 or "multiapplyresp" in url_lower:
                    applied_network["applied"] = True
        except Exception:
            pass

    page.on("response", _on_response)

    def is_confirmed_applied() -> bool:
        return applied_network["applied"] or _has_applied_confirmation(page)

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
        return ApplyOutcome(status=status, reason=reason, match_score=current_match_score)

    try:
        try:
            resp = page.goto(job.url, wait_until="commit", timeout=20_000)
            if resp and resp.status == 403:
                logger.info("Job %s returned 403 (expired or restricted); skipping.", job.job_id)
                return settle_and_return("skipped_external", "403 Access Denied")
        except Exception as nav_err:
            err_msg = str(nav_err)
            if "ERR_ABORTED" in err_msg or "net::" in err_msg:
                human_delay(1.5, 2.5)
                if is_login_page_url(page.url):
                    raise RuntimeError("Session expired (redirected to login after navigation abort).")
                if "access denied" in (page.title() or "").lower():
                    logger.info("Job %s blocked with Access Denied; skipping.", job.job_id)
                    return settle_and_return("skipped_external", "403 Access Denied")
                if "naukri.com" not in page.url.lower():
                    return settle_and_return("failed", f"Navigation aborted and landed off-Naukri: {page.url}")
            else:
                raise
        human_delay(2.0, 3.5)

        if is_login_page_url(page.url):
            raise RuntimeError("Session expired while opening job listing (redirected to login).")

        if "access denied" in (page.title() or "").lower():
            logger.info("Job %s shows Access Denied; skipping.", job.job_id)
            return settle_and_return("skipped_external", "403 Access Denied")

        btn, btn_text = _find_apply_button(page)
        if btn is None:
            if is_confirmed_applied():
                return settle_and_return("already_applied_on_site", "Already applied")
            return settle_and_return("failed", "Apply button not found")

        if btn_text.strip().lower() == "applied":
            return settle_and_return("already_applied_on_site", "Button indicates already applied")

        if is_external_apply_label(btn_text):
            logger.info("Skipping external job %s (%s)", job.job_id, btn_text)
            return settle_and_return("skipped_external", btn_text)

        if match_filter_enabled and resume_text.strip():
            jd_text = extract_job_description_from_page(page)
            score, match_reason = score_resume_job_match(
                resume_text=resume_text,
                job_title=job.title,
                job_company=job.company,
                job_description=jd_text,
            )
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

        _safe_click(btn)
        human_delay(2.0, 3.5)

        # Check if redirected away from Naukri immediately after click
        if "naukri.com" not in page.url.lower():
            return settle_and_return("skipped_external", f"Redirected to external URL: {page.url}")

        if is_confirmed_applied():
            return settle_and_return("applied", "Instant apply succeeded")

        # Handle intermediate Naukri questionnaire drawer/modal if it appeared
        drawer = page.locator(".chatbot_Drawer, [class*='chatbot_Drawer'], .apply-questionnaire-modal, div[role='dialog']").first
        try:
            if not drawer.is_visible(timeout=4_000):
                if is_confirmed_applied():
                    return settle_and_return("applied", "Instant apply succeeded")
                return settle_and_return("failed", "No confirmation or questionnaire drawer detected")
        except Exception:
            return settle_and_return("failed", "No confirmation or questionnaire drawer detected")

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

            resolution = solver.solve(question)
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
        return settle_and_return("failed", "Questionnaire did not reach applied confirmation")
    except Exception:
        try:
            page.remove_listener("response", _on_response)
        except Exception:
            pass
        raise


def safe_apply_to_job(
    page: Page,
    job: "JobListing",
    solver: QuestionnaireSolver,
    *,
    dry_run: bool = False,
    resume_text: str = "",
    match_filter_enabled: bool = False,
    match_threshold: int = 65,
) -> ApplyOutcome:
    """Wrapper around apply_to_job that catches all exceptions and returns a failed outcome."""
    import logging as _logging
    _log = _logging.getLogger(__name__)
    try:
        return apply_to_job(
            page,
            job,
            solver,
            dry_run=dry_run,
            resume_text=resume_text,
            match_filter_enabled=match_filter_enabled,
            match_threshold=match_threshold,
        )
    except Exception as exc:
        _log.warning("Unhandled exception on job %s (%s @ %s): %s", job.job_id, job.title, job.company, exc)
        return ApplyOutcome(status="failed", reason=str(exc)[:200])
