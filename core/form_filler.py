"""Shared DOM form-filling primitives reusable across job portal adapters."""

from __future__ import annotations

import json
import logging
import re
from typing import Sequence

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import Locator, Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

import config
from core.browser import human_delay
from core.questionnaire import QuestionItem

logger = logging.getLogger(__name__)

DEFAULT_DISALLOWED_PROMPTS = {
    "yes", "no", "save", "next", "submit", "skip", "continue", "cancel", "apply", "applied",
}


def is_page_closed_error(exc: BaseException, page: Page | None = None) -> bool:
    """Return True when a Playwright exception means the tab/context/browser was closed."""
    if not isinstance(exc, PlaywrightError):
        return False
    if page is not None:
        try:
            if page.is_closed():
                return True
        except Exception:
            pass
    msg = str(exc).lower()
    return "target page, context or browser has been closed" in msg or "target closed" in msg


def wait_visible(locator: Locator, timeout: int = 1_500) -> bool:
    """Wait up to `timeout` ms for a locator to become visible (unlike deprecated is_visible(timeout=...))."""
    try:
        locator.wait_for(state="visible", timeout=timeout)
        return True
    except PlaywrightTimeoutError:
        return False
    except Exception:
        return False


def safe_click(locator: Locator) -> None:
    """Click an element cleanly using force=True, falling back to native DOM evaluate click."""
    try:
        locator.click(force=True, timeout=1_500)
        return
    except Exception as exc:
        if is_page_closed_error(exc):
            raise
    try:
        locator.evaluate("el => el.click()")
        return
    except Exception as exc:
        if is_page_closed_error(exc):
            raise
    try:
        locator.dispatch_event("click")
    except Exception as exc:
        if is_page_closed_error(exc):
            raise


def get_choice_label_element_and_text(container: Locator, inp: Locator) -> tuple[Locator | None, str]:
    """Find the visible label element and text associated with a radio/checkbox input."""
    try:
        inp_id = inp.get_attribute("id")
        if inp_id:
            # Quote the ID as a CSS string so React/MUI IDs (e.g. ':r1:' or quotes) never break the selector.
            escaped_id = json.dumps(inp_id)
            lbl = container.locator(f"label[for={escaped_id}]").first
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


def extract_choice_labels(container: Locator, input_type: str) -> list[str]:
    """Read visible option labels associated with radio or checkbox inputs."""
    labels: list[str] = []
    inputs = container.locator(f"input[type='{input_type}']")
    for idx in range(inputs.count()):
        inp = inputs.nth(idx)
        _el, label_text = get_choice_label_element_and_text(container, inp)
        if label_text and label_text not in labels:
            labels.append(label_text)
    return labels


def select_single_choice(container: Locator, input_type: str, target_answer: str) -> bool:
    """Click/check a single radio or checkbox matching target_answer."""
    norm_target = target_answer.strip().lower()
    inputs = container.locator(f"input[type='{input_type}']")

    # Exact matches only: 'No' must never select 'Not sure'.
    for idx in range(inputs.count()):
        inp = inputs.nth(idx)
        click_el, label_text = get_choice_label_element_and_text(container, inp)
        val = (inp.get_attribute("value") or "").strip().lower()
        if label_text.lower() == norm_target or val == norm_target:
            if input_type == "checkbox":
                try:
                    if inp.is_checked():
                        return True
                except Exception:
                    pass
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


def extract_question_from_container(
    container: Locator,
    prompt_selector: str,
    *,
    disallowed_prompts: set[str] | None = None,
) -> tuple[QuestionItem | None, Locator | None]:
    """Extract the active unanswered question and its input container from a modal or drawer."""
    blocked = DEFAULT_DISALLOWED_PROMPTS if disallowed_prompts is None else disallowed_prompts
    prompt_candidates = container.locator(prompt_selector)
    prompt_text = ""
    count = prompt_candidates.count()
    for idx in range(count - 1, -1, -1):
        try:
            txt = (prompt_candidates.nth(idx).inner_text() or "").strip()
            if txt and len(txt) > 3 and txt.lower() not in blocked:
                prompt_text = txt
                break
        except Exception:
            continue

    if not prompt_text:
        return None, None

    # 1. Radio buttons (including custom-styled hidden radio inputs with visible labels)
    radio_options = extract_choice_labels(container, "radio")
    if radio_options:
        return QuestionItem(prompt=prompt_text, input_type="radio", options=radio_options), container

    # 2. Dropdown <select>
    select_el = container.locator("select:visible").first
    if select_el.count() > 0:
        options = []
        for opt in select_el.locator("option").all():
            txt = (opt.inner_text() or "").strip()
            low = txt.lower()
            if not txt:
                continue
            if re.fullmatch(r"[-–\s]*(?:please\s+)?select(?:\s+(?:an?\s+option|one))?[-–\s]*", low):
                continue
            options.append(txt)
        return QuestionItem(prompt=prompt_text, input_type="select", options=options), select_el

    # 3. Checkboxes (including custom-styled hidden checkbox inputs with visible labels)
    checkbox_options = extract_choice_labels(container, "checkbox")
    if checkbox_options:
        return QuestionItem(prompt=prompt_text, input_type="checkbox", options=checkbox_options), container

    # 4. Textarea
    textarea_el = container.locator("textarea:visible").first
    if textarea_el.count() > 0:
        return QuestionItem(prompt=prompt_text, input_type="textarea"), textarea_el

    # 5. Text / number / contenteditable inputs (checked BEFORE hidden file inputs)
    text_input = container.locator(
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
    file_input = container.locator("input[type='file']").first
    if file_input.count() > 0:
        prompt_lower = prompt_text.lower()
        is_file_prompt = any(
            kw in prompt_lower for kw in ("upload", "attach", "resume", "cv", "document", "file")
        )
        if file_input.is_visible() or is_file_prompt:
            return QuestionItem(prompt=prompt_text, input_type="file"), file_input

    return None, None


def fill_question_answer(container: Locator, question: QuestionItem, target: Locator, answer: str) -> bool:
    """Apply a resolved answer into an active questionnaire input widget."""
    try:
        if question.input_type == "radio":
            return select_single_choice(container, "radio", answer)

        if question.input_type == "checkbox":
            parts = [p.strip() for p in answer.replace(";", ",").split(",") if p.strip()]
            if not parts:
                return False
            # Every part must be ticked: half of an answer is a different answer.
            return all([select_single_choice(container, "checkbox", part) for part in parts])

        if question.input_type == "select":
            target.select_option(label=answer)
            return True

        if question.input_type == "file":
            later_btn = container.locator(
                "button, a, [role='button'], span, div, p, label"
            ).filter(
                has_text=re.compile(
                    r"(?:i['’]?ll\s*do\s*(?:it\s*)?later|upload\s*later|do\s*it\s*later)",
                    re.IGNORECASE,
                )
            ).last
            if later_btn.count() > 0 and later_btn.is_visible():
                safe_click(later_btn)
                logger.info("Clicked 'I'll do it later' / 'Upload later' for resume prompt.")
                human_delay(1.0, 1.8)
                return True

            resume_path = config.RESUME_PATH
            if resume_path and resume_path.exists():
                try:
                    target.set_input_files(str(resume_path))
                except Exception:
                    container.locator("input[type='file']").first.set_input_files(str(resume_path))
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


def close_container_safely(page: Page, container: Locator, close_selectors: Sequence[str]) -> None:
    """Close an open questionnaire modal/drawer without submitting."""
    for sel in close_selectors:
        btn = container.locator(sel).first
        try:
            if wait_visible(btn, timeout=1_000):
                safe_click(btn)
                return
        except Exception:
            continue
    try:
        page.keyboard.press("Escape")
    except Exception:
        pass
